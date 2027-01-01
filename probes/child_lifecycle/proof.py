"""Linux acceptance for `alula start child.alula.md`: replay a synthetic child
lifecycle (spawn wait archive stop clean verify) through Process only. The
double is a pinned Python script that writes its call trace outside the repo."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

if not __debug__:
    raise SystemExit("Assertions required")

cli = Path(sys.argv[1]).resolve(strict=True)
here = Path(__file__).resolve().parent
registry = here.parent / "pilot040" / "process-registry.md"
machine = here / "child.alula.md"
trace = shutil.which("strace")
assert trace and machine.is_file() and registry.is_file()

OPS = ("spawn", "wait", "archive", "stop", "clean", "verify")
def sha(b):
    return hashlib.sha256(b).hexdigest()


def double_source(root):
    return f'''#!/usr/bin/python3
import os, sys
op, ticket = sys.argv[1:]
fault = os.environ.get("FAULT", "")
with open({str(root / "calls")!r}, "a") as log:
    print(op, ticket, len(sys.stdin.read()), os.getcwd(), file=log)
if fault == "op":
    op = "wait" if op == "spawn" else "spawn"
if fault == "ticket":
    ticket = "e" * 64
if fault == "stderr":
    sys.stderr.write("x" * 1025)
if fault == "deadline":
    import time
    time.sleep(4)
sys.stdout.write(op + ":" + ticket)
if fault == "lf":
    print()
if fault == "huge":
    sys.stdout.write("x" * 8192)
sys.exit(3 if fault == "rc" else 0)
'''

def case(root, stop, fault):
    """Run the lifecycle with the double failing `fault` at operation `stop`.
    `stop` None is the clean run."""
    root.mkdir()
    repo = root / "repo"
    program = root / "double"
    program.write_text(double_source(root))
    program.chmod(0o700)
    env = dict(PATH="/usr/bin:/bin", HOME=str(root), GIT_CONFIG_NOSYSTEM="1", FAULT=fault or "")
    if "LD_LIBRARY_PATH" in os.environ:
        env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]

    def run(*cmd, rc=0):
        p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, timeout=60)
        assert p.returncode == rc, (stop, fault, p.returncode, p.stdout[:300], p.stderr[:500])
        return p.stdout

    run("git", "init", "-q", repo)
    run("git", "-C", repo, "-c", "user.name=test", "-c", "user.email=t@example.org",
        "commit", "--allow-empty", "-qm", "base")
    pin = run(cli, "snapshot-id", repo, program).decode().strip()
    ticket = sha(f"{stop}{fault}".encode())[:64]
    common = dict(program=str(program), folder=str(repo), lifetime="foreground", stdin="",
                  program_sha256=sha(program.read_bytes()), snapshot_id=pin)
    grants = {op + "0": dict(common, argv=[op, ticket], env={"set": {
        "PATH": "/usr/bin:/bin", "FAULT": fault if op == stop else "none"}}) for op in OPS}
    data = json.dumps(dict(version=1, grants=grants)).encode()
    (root / "grant.json").write_bytes(data)
    timeout = 2000 if fault == "deadline" else 5000
    (root / "executor.toml").write_text(
        f'authority = "{root}"\ngrant_sha256 = "{sha(data)}"\n'
        f'timeout_ms = {timeout}\nstdout_limit = 4096\nstderr_limit = 1024\n')
    (root / "input.json").write_text(json.dumps(
        dict(program=str(program), folder=str(repo), tickets=[ticket], required=1)))

    sent = OPS if stop is None else OPS[:OPS.index(stop) + 1]
    start = ["start", machine, "--registry", registry, "--config", "executor.toml",
             "--input", "input.json"]
    log = root / "trace"
    result = None
    for i in range(3):
        args = ["resume", instance] if i else start
        out = run(trace, "--seccomp-bpf", "-f", "-qq", "-s", "1024", "-e", "trace=execve,execveat",
                  "-o", log, cli, *args, rc=0 if stop is None else 1)
        launches = [line for line in log.read_text().splitlines()
                    if "execve(" in line or "execveat(" in line]
        assert len(launches) == (1 if i else len(sent) + 1), (stop, fault, launches)
        if i:
            assert out == result and journal.read_bytes() == before
            assert (root / "calls").read_text() == calls
            continue
        result = out
        instance = out.split()[1].decode()
        journal = root / ".alula" / instance / "inst.journal"
        before = journal.read_bytes()
        calls = (root / "calls").read_text()
        assert calls == "".join(f"{op} {ticket} 0 {repo}\n" for op in sent), calls
        assert before.count(b"admit process-") == len(sent), before
        if fault == "deadline":
            assert b"proc-running-deadline" in before, before
        else:
            assert before.count(b"done process-") == len(sent), before
        for line, op in zip(launches[1:], sent):
            assert f'execve("{program}", ' + json.dumps([str(program), op, ticket]) in line, line
        lines = out.decode().splitlines()
        assert lines[1] == ("finished Closed" if stop is None else "finished Unknown"), (stop, fault, lines)
        if stop is None:
            assert ticket in "\n".join(lines[2:]), lines
    print("PASS", stop, fault, len(sent))


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for stop in ("spawn", "clean"):
        case(root / f"{stop}-deadline", stop, "deadline")
    for stop in (None,) + OPS:
        for fault in ("op", "ticket", "lf", "huge", "rc", "stderr") if stop else ("",):
            case(Path(tmp) / f"{stop}-{fault}", stop, fault)
