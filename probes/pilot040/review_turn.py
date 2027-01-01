"""Replay a closed, synthetic, single-turn profile through Process only."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

if not __debug__:
    raise SystemExit("Assertions required")

cli = Path(sys.argv[1]).resolve(strict=True)
here = Path(__file__).resolve().parent
trace = shutil.which("strace")
assert trace


def sha(b):
    return hashlib.sha256(b).hexdigest()


def case(mode, steps, **changes):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        repo = root / "repo"
        program = root / "bb-double"
        # Pin the complete double including its event generator in a single grant.
        source = (here / "issuance/bb-double").read_bytes()
        header, body = source.split(b"\n", 1)
        program.write_bytes(header + b"\n" + (here / "wide_fixture.py").read_bytes() + b"\n" + body)
        program.chmod(0o700)
        fixture = root / "fixture"
        (fixture / "reviewer.agent").mkdir(parents=True)
        (fixture / "reviewer.agent/prompt").write_text("one attempt")
        subject = " ".join(c * 64 for c in "abc")
        (fixture / "challenge").write_text(subject)
        (fixture / "mode").write_text(mode)
        env = dict(PATH="/usr/bin:/bin", HOME=tmp, GIT_CONFIG_NOSYSTEM="1")
        if "LD_LIBRARY_PATH" in os.environ:
            env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]

        def run(*cmd, rc=0):
            p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, timeout=60)
            assert p.returncode == rc, (mode, p.returncode, p.stdout[:300], p.stderr[:500])
            return p.stdout

        run("git", "init", "-q", repo)
        run("git", "-C", repo, "-c", "user.name=test", "-c", "user.email=t@example.org",
            "commit", "--allow-empty", "-qm", "base")
        pin = run(cli, "snapshot-id", repo, program).decode().strip()
        common = dict(program=str(program), folder=str(repo), lifetime="foreground", stdin="",
                      program_sha256=sha(program.read_bytes()), snapshot_id=pin,
                      env={"set": {"PATH": "/usr/bin:/bin"}})
        commands = {op: ["thread", op, "thr_r"] + (["--all"] if op == "log" else []) + ["--json"]
                    for op in ("show", "output", "log")}
        commands["status"] = ["status", "--json"]
        grants = {op: dict(common, argv=args) for op, args in commands.items()}
        data = json.dumps(dict(version=1, grants=grants)).encode()
        (root / "grant.json").write_bytes(data)
        limit = 65536 if mode.startswith("wide-") or mode == "wide" else 4096
        (root / "executor.toml").write_text(
            f'authority = "{tmp}"\ngrant_sha256 = "{sha(data)}"\n'
            f'timeout_ms = 5000\nstdout_limit = {limit}\nstderr_limit = 1024\n')
        inputs = dict(program=str(program), folder=str(repo), reviewer="thr_r", author="thr_a",
                      server="server", parent="thr_p", project="proj", host="linux", turn="t-1", request="req",
                      prompt="one attempt", patch="a"*64, evidence="b"*64, snapshot="c"*64)
        inputs.update(changes)
        (root / "input.json").write_text(json.dumps(inputs))
        success = steps == 7 and mode in ("ok", "reject", "before-turn", "interleaved",
                                          "wider-request", "wide", "wide-reject")
        start = ["start", here / "review-turn.alula.md", "--registry", here / "process-registry.md",
                 "--config", "executor.toml", "--input", "input.json"]
        log = root / "trace"
        if mode in ("interrupt", "reread-interrupt"):
            child = subprocess.Popen([cli, *start], cwd=root, env=env,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                for _ in range(600):
                    if (fixture / "reading").exists() or child.poll() is not None:
                        break
                    time.sleep(0.05)
                assert (fixture / "reading").exists() and child.poll() is None
            finally:
                child.kill()
                (fixture / "release").touch()
                child.communicate(timeout=60)
            assert child.returncode == -9
            for _ in range(600):
                if (fixture / "left").exists():
                    break
                time.sleep(0.05)
            assert (fixture / "left").exists()
            journal, = (root / ".alula").glob("*/inst.journal")
            before = journal.read_bytes()
            assert before.count(b"admit process-") == steps and before.count(b"done process-") == steps - 1
            for _ in range(2):
                result = run(trace, "--seccomp-bpf", "-f", "-qq", "-e", "trace=execve,execveat",
                             "-o", log, cli, "resume", journal.parent.name, rc=3)
                assert f"unknown process-{steps}".encode() in result and journal.read_bytes() == before
                assert log.read_text().count("execve") == 1
            print("PASS interrupted history, two resumes without launch")
            return
        for i in range(3):
            args = ["resume", instance] if i else start
            result = run(trace, "--seccomp-bpf", "-f", "-qq", "-s", "1024", "-e", "trace=execve,execveat",
                         "-o", log, cli, *args, rc=0 if success else 1)
            launches = [line for line in log.read_text().splitlines()
                        if "execve(" in line or "execveat(" in line]
            assert len(launches) == (1 if i else steps + 1), (mode, launches)
            if i:
                assert result == first
                if steps:
                    assert journal.read_bytes() == before
                else:
                    assert not journal.exists() and not journal.is_symlink()
                continue
            for line, op in zip(launches[1:], ("status", "show", "output", "log", "show", "output", "log")):
                assert f'execve("{program}", ' + json.dumps([str(program)] + commands[op]) in line, line
            first = result
            instance = result.split()[1].decode()
            journal = root / ".alula" / instance / "inst.journal"
            if not steps:
                assert not journal.exists() and not journal.is_symlink()
            before = journal.read_bytes() if steps else b""
            assert before.count(b"admit process-") == before.count(b"done process-") == steps, before
            verdict = ("ALULA_REJECT " if mode in ("reject", "wide-reject") else "ALULA_ACCEPT ") + subject
            expected = ["finished Done", verdict] if success else ["finished Unknown"]
            assert result.decode().splitlines()[1:] == expected, (mode, result)
        print("PASS", mode, list(changes), steps)


case("wide", 7)
case("wide-reject", 7)
for mode in ("wide-second-answer", "wide-second-turn", "wide-foreign-thread", "wide-cancelled",
             "wide-late-input", "wide-duplicate-seq", "wide-foreign-turn", "wide-wrong-request",
             "wide-mentions", "wide-final-conflict", "wide-late-cancel",
             "fraction", "boolean", "bad-note", "null-scope", "bad-item", "late-answer",
             "empty-input", "empty-array"):
    case(mode, 4)
case("interleaved", 7)
case("wider-request", 7)
case("interrupt", 4)
case("before-turn", 7)
case("before-foreign", 4)
case("ok", 7)
case("reject", 7)
for mode in ("bad-server", "bad-owner", "bad-host", "bad-project"):
    case(mode, 1)
for mode in ("parent", "busy"):
    case(mode, 2)
for mode in ("legacy", "lost", "failed-output", "extra-output", "cut-error"):
    case(mode, 3)
for mode in ("turn", "missing", "foreign", "duplicate", "extra", "tell", "prompt", "answer",
             "empty", "late", "reuse", "partial", "huge", "bad-order", "wrong-thread",
             "cancelled", "other-turn", "cut-valid", "missing-prefix"):
    case(mode, 4)
for field in ("host", "project", "parent", "server"):
    case("ok", 1, **{field: "other"})
for field in ("patch", "evidence", "snapshot"):
    case("ok", 3, **{field: "d"*64})
for field in ("turn", "request", "prompt"):
    case("ok", 4, **{field: "other"})
for field in ("parent", "busy", "queued", "id", "host", "project"):
    case("second-" + field, 5)
for mode in ("double-complete", "bad-request-scope", "not-text"):
    case(mode, 4)
for mode in ("answer", "output-cut", "output-error"):
    case("reread-" + mode, 6)
for mode in ("turn", "seq", "note", "log-cut", "log-error", "interrupt"):
    case("reread-" + mode, 7)
for field in ("patch", "evidence", "snapshot"):
    for bad in ("A"*64, "a"*63, "a"*65, "a"*63 + "g", "a"*63 + "\n"):
        case("ok", 0, **{field: bad})
