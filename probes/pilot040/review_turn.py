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
sys.path.insert(0, str(here))
from owner_fixture import install

trace = shutil.which("strace")
assert trace


def sha(b):
    return hashlib.sha256(b).hexdigest()


def evidence(x):
    fields = ["alula-review-v2", x["repo"], x["instance"], str(x["generation"]), x["key"],
              str(x["wave"]), str(x["slot"]), str(x["attempt"]), "author", x["author"],
              x["author_issue"], "reviewer", x["reviewer"], x["reviewer_issue"],
              sha(x["prompt"].encode()), x["base"], x["tree"], x["patch"], x["rights"],
              x["checks"], x["snapshot"]]
    return sha("\n".join(fields).encode())


def issue(program, folder, role, actor, prompt):
    argv = [str(program), "thr_p", "thread", "spawn", "--prompt-file",
            str(folder / (role + ".agent") / "prompt"), "--json"]
    prefix = "\n".join(json.dumps(arg) for arg in argv)
    manifest = prefix + "\n" + sha(prompt.encode())
    request = json.dumps(dict(instruction="PilotSpawn", input=sha(manifest.encode())), separators=(",", ":"))
    pin = sha(request.encode())
    issued = sha(f"pilot-{pin}:agent-1".encode())
    receipt = json.dumps(dict(key=issued, digest=pin, answer=actor), separators=(",", ":"))
    record = dict(prefix=prefix, issued=issued, receipt=receipt,
                  completed=f"instance pilot-{pin}\nfinished Done\n{actor}\n")
    return pin, {"$record": "Issue", "fields": record}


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
                      prompt="one attempt", patch="a"*64, snapshot="c"*64, repo="0"*64,
                      instance="demo", generation=1, key="1"*64, wave=2, slot=3, attempt=4,
                      author_prompt="author", base="5"*40, tree="6"*40,
                      rights="8"*64, checks="9"*64)
        if mode == "utf8":
            inputs.update(prompt="Проверка\nАлула", base="5"*64, tree="6"*64, attempt=123)
        (fixture / "reviewer.agent/prompt").write_bytes(inputs["prompt"].encode())
        for role in ("author", "reviewer"):
            prompt = inputs["prompt" if role == "reviewer" else "author_prompt"]
            inputs[role + "_issue"], inputs[role + "_record"] = issue(program, fixture, role, inputs[role], prompt)
        inputs["evidence"] = evidence(inputs)
        inputs.update(changes)
        if mode == "swap":
            inputs["author_issue"], inputs["reviewer_issue"] = inputs["reviewer_issue"], inputs["author_issue"]
        if mode == "same":
            inputs["author_issue"] = inputs["reviewer_issue"]
        if mode.startswith("alter-"):
            _, role, field = mode.split("-")
            record = inputs[role + "_record"]["fields"]
            if field == "pair":
                record["issued"] = "0"*64
                record["receipt"] = json.dumps(dict(json.loads(record["receipt"]), key=record["issued"]))
            elif field in ("answer", "digest", "key"):
                record["receipt"] = json.dumps(dict(json.loads(record["receipt"]), **{field: "f"*64}))
            else:
                record[field] += "x"
        if mode in ("malformed", "same"):
            inputs["evidence"] = evidence(inputs)
        seal = install(root, inputs)
        if mode == "owner-forged":
            inputs["attempt"] += 1
            inputs["evidence"] = evidence(inputs)
        if mode == "owner-author":
            inputs["author"] = "thr_substitute"
            inputs["author_record"]["fields"]["receipt"] = json.dumps(dict(
                json.loads(inputs["author_record"]["fields"]["receipt"]), answer=inputs["author"]))
            inputs["author_record"]["fields"]["completed"] = inputs["author_record"]["fields"]["completed"].replace(
                "thr_a", inputs["author"])
            inputs["evidence"] = evidence(inputs)
        if mode == "owner-turn":
            inputs["turn"] = "t-2"
        if mode == "owner-format":
            inputs["author_record"]["fields"]["receipt"] += " "
        if mode == "owner-server":
            inputs["server"] = "alien"
        if mode == "owner-suffix":
            seal.write_bytes(seal.read_bytes() + b"x")
        if mode == "owner-short":
            seal.write_bytes(seal.read_bytes()[:-1])
        if mode == "owner-missing":
            seal.unlink()
        if mode == "owner-link":
            seal.rename(root / "copy")
            seal.symlink_to(root / "copy")
        reads = 2 if mode in ("owner-replace", "owner-rewrite", "owner-remove", "owner-grant") else int(steps > 0 or mode.startswith("owner-"))
        subject = " ".join(inputs[key] for key in ("patch", "evidence", "snapshot"))
        (fixture / "challenge").write_text(subject)
        (root / "input.json").write_text(json.dumps(inputs))
        success = steps == 8 and mode in ("ok", "utf8", "reject", "before-turn", "interleaved",
                                          "wider-request", "wide", "wide-reject", "codex-ok")
        if success:
            reads = 2
        start = ["start", here / "review-turn.alula.md", "--registry", here / "review-registry.md",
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
                if reads:
                    assert journal.read_bytes() == before
                else:
                    assert not journal.exists() and not journal.is_symlink()
                continue
            for line, op in zip(launches[1:], ("status", "show", "output", "log", "show", "output", "log", "status")):
                assert f'execve("{program}", ' + json.dumps([str(program)] + commands[op]) in line, line
            first = result
            instance = result.split()[1].decode()
            journal = root / ".alula" / instance / "inst.journal"
            if not reads:
                assert not journal.exists() and not journal.is_symlink()
            before = journal.read_bytes() if reads else b""
            assert before.count(b"admit process-") == before.count(b"done process-") == steps, before
            assert before.count(b"admit files-") == before.count(b"done files-") == reads, before[:500]
            if mode == "ok" and success:
                seal.unlink()
            verdict = ("ALULA_REJECT " if mode in ("reject", "wide-reject") else "ALULA_ACCEPT ") + subject
            expected = ["finished Done", verdict] if success else ["finished Unknown"]
            assert result.decode().splitlines()[1:] == expected, (mode, result)
        print("PASS", mode, list(changes), steps)


for fault in ("server", "owner", "host", "project", "error", "cut"):
    case("final-" + fault, 8)
case("wide", 8)
case("wide-reject", 8)
for mode in ("wide-second-answer", "wide-second-turn", "wide-foreign-thread", "wide-cancelled",
             "wide-late-input", "wide-duplicate-seq", "wide-foreign-turn", "wide-wrong-request",
             "wide-mentions", "wide-final-conflict", "wide-late-cancel",
             "fraction", "boolean", "bad-note", "null-scope", "bad-item", "late-answer",
             "empty-input", "empty-array"):
    case(mode, 4)
case("interleaved", 8)
case("wider-request", 8)
case("interrupt", 4)
case("before-turn", 8)
case("before-foreign", 4)
case("ok", 8)
case("reject", 8)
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
    case("ok", 0, **{field: "d"*64})
for field in ("turn", "request"):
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
case("utf8", 8)
for field in ("repo", "key", "author_issue", "reviewer_issue", "checks", "rights"):
    case("ok", 0, **{field: "e"*64})
for field in ("wave", "generation", "slot", "attempt"):
    case("ok", 0, **{field: 10})
    case("malformed", 0, **{field: 0})
for field in ("base", "tree"):
    case("ok", 0, **{field: "e"*40})
    case("malformed", 0, **{field: "e"*64})
for field in ("instance", "author", "reviewer", "prompt"):
    case("ok", 0, **{field: "other"})
for field in ("instance", "author", "reviewer"):
    case("malformed", 0, **{field: "split\nfield"})
case("same", 0)
case("malformed", 0, instance="a"*129)
case("swap", 0)
case("ok", 0, author_prompt="different")
for role in ("author", "reviewer"):
    for field in ("prefix", "issued", "answer", "digest", "key", "pair", "completed", "receipt"):
        case(f"alter-{role}-{field}", 0)

for fault in ("forged", "format", "author", "turn", "server", "suffix", "short", "missing", "link"):
    case("owner-" + fault, 0)
for fault in ("replace", "rewrite", "remove", "grant"):
    case("owner-" + fault, 8)

case("codex-ok", 8)
for fault in ("start", "missing", "method", "unknown", "id", "provider", "scope", "thread", "seq", "progress"):
    case("codex-" + fault, 4)
