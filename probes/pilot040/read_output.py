"""Read one JSON report using unrelated pinned tools. Local files only."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve(strict=True)
tracer = shutil.which("strace")
assert tracer, "strace required"
here = Path(__file__).resolve().parent
machine = here / "read-output.alula.md"
registry = here / "process-registry.md"
expected = "проверка №200"
valid = json.dumps({"output": expected}, ensure_ascii=False).encode() + b"\n"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def case(program, argv, payload, success, wrong=False, mode=None):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        env = dict(PATH="/usr/bin:/bin", HOME=tmp, GIT_CONFIG_NOSYSTEM="1")
        if "LD_LIBRARY_PATH" in os.environ:
            env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]

        def run(*cmd, rc=0):
            p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, timeout=60)
            assert p.returncode == rc, (cmd, p.returncode, p.stdout[:200], p.stderr[:500])
            if rc and not wrong:
                assert b"unverified report" in p.stderr, (p.stdout, p.stderr)
            return p.stdout

        repo = root / "repo"
        if program:
            program = str(Path(program).resolve(strict=True))
        target = expected
        if mode:
            fixture = root / "fixture"
            (fixture / "reviewer.agent").mkdir(parents=True)
            (fixture / "reviewer.agent/prompt").write_text("one attempt")
            subject = " ".join(c * 64 for c in "abc")
            (fixture / "challenge").write_text(subject)
            (fixture / "mode").write_text(mode)
            target = "ALULA_ACCEPT " + subject
            double = root / "bb-double"
            double.write_bytes((here / "issuance/bb-double").read_bytes())
            double.chmod(0o700)
            program = str(double)
        run("git", "init", "-q", repo)
        (repo / "report").write_bytes(payload)
        run("git", "-C", repo, "add", "report")
        run("git", "-C", repo, "-c", "user.name=test", "-c", "user.email=t@example.org",
            "commit", "-qm", "base")
        pin = run(cli, "snapshot-id", repo, program).decode().strip()
        grant = dict(program=program, folder=str(repo), lifetime="foreground", stdin="",
                     argv=argv, program_sha256=sha(Path(program).read_bytes()), snapshot_id=pin,
                     env={"set": {"PATH": "/usr/bin:/bin"}})
        data = json.dumps(dict(version=1, grants={"read": grant})).encode()
        (root / "grant.json").write_bytes(data)
        (root / "executor.toml").write_text(
            f'authority = "{tmp}"\ngrant_sha256 = "{sha(data)}"\n'
            'timeout_ms = 5000\nstdout_limit = 4096\nstderr_limit = 1024\n')
        (root / "input.json").write_text(json.dumps(dict(program=program, folder=str(repo),
            argv=argv + (["--help"] if wrong else []), expected=target)))
        status = 0 if success else 1
        for i, args in enumerate([["start", machine, "--registry", registry, "--config",
                                   "executor.toml", "--input", "input.json"], ["resume"]]):
            trace = root / "trace"
            if i:
                args.append(answer.split()[1].decode())
            result = run(tracer, "-qq", "-f", "-e", "trace=execve,execveat", "-o", trace,
                         cli, *args, rc=status)
            launches = [line for line in trace.read_text().splitlines() if "execve(" in line or "execveat(" in line]
            assert len(launches) == (1 if wrong or i else 2), launches
            if wrong:
                return
            if i:
                assert result == answer and journal.read_bytes() == before
                continue
            assert f'execve("{program}",' in launches[1], launches
            answer = result
            journal = root / ".alula" / answer.split()[1].decode() / "inst.journal"
            before = journal.read_bytes()
            assert before.count(b"admit process-") == before.count(b"done process-") == 1
            if success:
                assert answer.splitlines()[1:] == [b"finished Done", target.encode()], answer
            else:
                assert b"finished Failed" in answer, answer


for tool, args in [("/usr/bin/cat", ["report"]), ("/usr/bin/sed", ["-n", "p", "report"])]:
    case(tool, args, valid, True)
    case(tool, args, valid, False, wrong=True)
    print("PASS exact grant, replay and wrong argv", tool)

for payload in [b"", b"\xff", b"{", b"null", b"[]", b"{}", b'{"output":1}', b'{"output":"other"}',
                b'{"output":"bad",' + valid[1:], b'{"extra":1,' + valid[1:],
                valid + valid, valid + b" " * 4096]:
    case("/usr/bin/cat", ["report"], payload, False)
print("PASS invalid UTF-8, rejected reports, truncation and replay")

for mode in ("accept", "reject", "legacy", "lost"):
    case(None, ["thread", "output", "thr_r", "--json"], b"", mode == "accept", mode=mode)
print("PASS isolated output double, exact text only, no review authorization")
