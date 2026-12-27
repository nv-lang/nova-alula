import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time

CLI = Path(sys.argv[1]).resolve()
HERE = Path(__file__).resolve().parent
PROCESS = HERE.parent / "process036"
ARGV = ["thread", "tell", "thr_test", "--mode", "auto", "--message-file", "-"]
START = b"Start\n"
NEXT = "Next тест\n".encode()

DOUBLE = """#!/usr/bin/python3
import json, os, sys, time
from pathlib import Path

expected = json.loads(Path("expected.json").read_text())
body = sys.stdin.buffer.read()
assert sys.argv[1:] == expected["argv"]
assert body.hex() == expected["body"]
with Path("delivered").open("wb") as delivered:
    delivered.write(body)
    delivered.flush()
    os.fsync(delivered.fileno())
with Path("../requests").open("ab") as requests:
    requests.write((Path.cwd().name + "\\n").encode())
    requests.flush()
    os.fsync(requests.fileno())
for folder in [".", ".."]:
    fd = os.open(folder, os.O_DIRECTORY)
    os.fsync(fd)
    os.close(fd)
if expected["wait"]:
    Path("ready").touch()
    deadline = time.monotonic() + 10
    while not Path("release").exists() and time.monotonic() < deadline:
        time.sleep(0.01)
sys.exit(expected["code"])
"""


def configure(root, name, body, code, wait=False):
    authority = root / name
    authority.mkdir()
    program = authority / "bb"
    program.write_text(DOUBLE)
    program.chmod(0o700)
    request = dict(program=str(program), argv=ARGV, folder=str(authority),
                   stdin=body.decode())
    grant = json.dumps(dict(request, lifetime="foreground")).encode()
    (authority / "grant.json").write_bytes(grant)
    (authority / "input.json").write_text(json.dumps(request))
    (authority / "expected.json").write_text(json.dumps(
        dict(argv=ARGV, body=body.hex(), code=code, wait=wait)))
    (authority / "executor.toml").write_text(
        f'authority = "{authority}"\ngrant_sha256 = "{hashlib.sha256(grant).hexdigest()}"\n'
        'timeout_ms = 5000\nstdout_limit = 1024\nstderr_limit = 512\n')
    return [CLI, "prepare", PROCESS / "process.alula.md", "--id", name,
            "--registry", PROCESS / "registry.md", "--config",
            authority / "executor.toml", "--input", authority / "input.json"]


def call(root, command, status=0):
    p = sp.run(command, cwd=root, capture_output=True, timeout=12)
    assert p.returncode == status, (p.returncode, p.stdout, p.stderr)
    return p


def until(predicate, p):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and p.poll() is None:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("child did not reach the crash barrier")


def interrupt_prepare(root, cmd, lib, phase, published):
    env = dict(os.environ, LD_PRELOAD=str(lib), ALULA_TEST_PUBLISH_STOP=phase)
    with sp.Popen(cmd, cwd=root, env=env, stdout=sp.PIPE, stderr=sp.PIPE) as p:
        try:
            until(lambda: os.waitid(os.P_PID, p.pid, os.WSTOPPED | os.WNOHANG |
                                     os.WNOWAIT) is not None, p)
            assert published.is_dir() == (phase == "after")
            busy = call(root, cmd, 1)
            assert b"already owned" in busy.stderr
            if phase == "before":
                assert b"no such instance" in call(root, [CLI, "resume", cmd[4]], 1).stderr
        finally:
            p.kill()
            p.communicate(timeout=10)
        assert p.returncode == -9


def fault(root, command, lib, mode, evidence):
    env = dict(os.environ, LD_PRELOAD=str(lib), ALULA_TEST_PREPARE_FAULT=mode)
    p = sp.run(command, cwd=root, env=env, capture_output=True, timeout=12)
    assert p.returncode != 0 and not p.stdout, (p.returncode, p.stdout, p.stderr)
    assert evidence in p.stderr, p.stderr


def read_requests(root):
    path = root / "requests"
    return path.read_text().splitlines() if path.exists() else []


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    lib = root / "prepare_fault.so"
    sp.run(["cc", "-shared", "-fPIC", HERE / "prepare_fault.c", "-ldl", "-o", lib],
           check=True)
    start = configure(root, "first", START, 0)
    successor = configure(root, "previous-run", NEXT, 1)
    first = root / ".alula" / "first"
    next_instance = root / ".alula" / "previous-run"

    for mode, evidence in [
        ("snapshot-rename", b"the snapshot is not on the disk"),
        ("snapshot-fsync", b"the snapshot is visible but not on the disk"),
        ("legacy-pins", b"initial snapshot pins do not match"),
    ]:
        fault(root, start, lib, mode, evidence)
        assert not first.exists()
        assert not read_requests(root)

    # The first publication creates .alula. A failure syncing its parent
    # must block both confirmation and later dispatch until it succeeds.
    fresh = root / "fresh-root"
    fresh.mkdir()
    cwd_test = configure(fresh, "first", START, 0)
    cwd_instance = fresh / ".alula" / "first"
    fault(fresh, cwd_test, lib, "cwd-fsync", b"cannot sync instance publication")
    assert cwd_instance.is_dir()
    fault(fresh, cwd_test, lib, "cwd-fsync", b"cannot sync instance publication")
    fault(fresh, [CLI, "resume", "first"], lib, "cwd-fsync",
          b"cannot confirm instance publication")
    assert not read_requests(fresh)
    assert not call(fresh, cwd_test).stdout
    call(fresh, [CLI, "resume", "first"])
    assert read_requests(fresh) == ["first"]

    interrupt_prepare(root, start, lib, "before", first)
    assert not call(root, start).stdout
    interrupt_prepare(root, successor, lib, "after", next_instance)
    for cmd in [start, successor]:
        assert not call(root, cmd).stdout
    assert not read_requests(root)
    assert not (first / "inst.journal").exists()
    assert not (next_instance / "inst.journal").exists()

    input_path = successor[-1]
    original = input_path.read_bytes()
    input_path.write_bytes(original + b"\n")
    assert b"prepare conflict" in call(root, successor, 1).stderr
    input_path.write_bytes(original)
    alternate = root / "alternate.json"
    alternate.write_bytes(original)
    assert b"prepare conflict" in call(root, successor[:-1] + [alternate], 1).stderr

    for name in ["first", "previous-run"]:
        result = call(root, [CLI, "resume", name])
        assert b"finished Done" in result.stdout
        assert not result.stdout.split(b"finished Done\n", 1)[1].strip()
    assert "done process-1 exit1 0:" in (first / "inst.journal").read_text()
    assert "done process-1 exit1 1:" in (next_instance / "inst.journal").read_text()
    assert read_requests(root) == ["first", "previous-run"]
    assert (root / "previous-run" / "delivered").read_bytes() == NEXT
    for cmd in [start, successor]:
        assert not call(root, cmd).stdout
        call(root, [CLI, "resume", cmd[4]])
    assert read_requests(root) == ["first", "previous-run"]

    # A separate reservation checks death with no recorded process outcome.
    crash = configure(root, "crash", NEXT, 1, wait=True)
    call(root, crash)
    with sp.Popen([CLI, "resume", "crash"], cwd=root, stdout=sp.PIPE,
                  stderr=sp.PIPE) as p:
        try:
            until(lambda: (root / "crash" / "ready").exists(), p)
            assert (root / "crash" / "delivered").read_bytes() == NEXT
            busy = call(root, [CLI, "resume", "crash"], 1)
            assert b"already owned" in busy.stderr
        finally:
            p.kill()
            p.wait(timeout=5)
            (root / "crash" / "release").touch()
            p.communicate(timeout=10)
        assert p.returncode == -9
    for _ in range(2):
        assert not call(root, crash).stdout
        result = call(root, [CLI, "resume", "crash"], 3)
        assert b"unknown process-1" in result.stdout
    journal = (root / ".alula" / "crash" / "inst.journal").read_text()
    assert journal.splitlines().count("admit process-1") == 1
    assert "done process-1" not in journal
    assert read_requests(root) == ["first", "previous-run", "crash"]
    print("PASS publication crashes, snapshot and cwd failures, contention, input conflict, exact argv/stdin, and one effect per reservation")
