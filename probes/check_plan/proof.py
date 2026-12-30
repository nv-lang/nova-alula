"""Exercise a typed, pinned plan against real local child processes."""
import hashlib
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "process039"))
from index_control import prepare

cli = Path(sys.argv[1]).resolve(strict=True)
program = Path(sys.executable).resolve(strict=True)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def exercise(root, mode, code):
    repo, _ = prepare(root)
    ledger = root / "runs"
    snap = sp.check_output([cli, "snapshot-id", repo, program], timeout=30).decode().strip()
    grants, checks = {}, []
    names = ["first", mode, "third"]
    for name in names:
        cmd = dict(program=str(program), argv=["-I", str(here / "check.py"), name],
                   folder=str(repo), stdin="")
        grants[name] = dict(cmd, lifetime="foreground", program_sha256=sha(program.read_bytes()),
                            snapshot_id=snap, env={"set": {"OUT": str(ledger), "ROOT": str(root)}})
        checks.append({"$record": "Check", "fields": dict(cmd, name=name, grant=name)})
    data = json.dumps(dict(plan_id="verify", fingerprint=sha(json.dumps(checks).encode()),
                           checks=checks)).encode()
    manifest = json.dumps(dict(version=1, grants=grants,
                               plan=dict(field="checks", input_sha256=sha(data)))).encode()
    (root / "input.json").write_bytes(data)
    (root / "grant.json").write_bytes(manifest)
    (root / "executor.toml").write_text(
        f'authority = "{root}"\ngrant_sha256 = "{sha(manifest)}"\n'
        'timeout_ms = 30000\nstdout_limit = 1024\nstderr_limit = 1024\n')
    start = [cli, "prepare", here / "check_plan.alula.md", "--id", "verify",
             "--registry", here / "registry.md", "--config", "executor.toml", "--input", "input.json"]
    sp.run(start, cwd=root, check=True, timeout=60, stdout=sp.PIPE)
    assert not ledger.exists()
    resume = [cli, "resume", "verify"]
    if mode == "hang":
        child = sp.Popen(resume, cwd=root, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        try:
            deadline = time.monotonic() + 30
            while not ledger.exists() or ledger.read_text().splitlines() != names[:2]:
                assert child.poll() is None and time.monotonic() < deadline
                time.sleep(0.01)
        finally:
            child.kill()
            child.wait(timeout=10)
            (root / "release").touch()
    first, replay = [sp.run(resume, cwd=root, capture_output=True, timeout=60) for _ in range(2)]
    assert (first.returncode, first.stdout) == (replay.returncode, replay.stdout), (first, replay)
    if mode == "hang":
        assert first.returncode == 3 and b"unknown process-2" in first.stdout, first
        assert ledger.read_text().splitlines() == names[:2]
        return
    assert first.returncode == 0, first
    passed = mode == "stderr"
    expected = names if passed else names[:2]
    assert ledger.read_text().splitlines() == expected
    assert first.stdout.splitlines()[1] == (b"finished Passed" if passed else b"finished Failed")
    result = json.loads(first.stdout.splitlines()[2])["fields"]
    assert result["total"] == 3
    rows = [r["fields"] for r in result["results"]]
    assert [(r["ordinal"], r["grant"]) for r in rows] == list(enumerate(expected, 1))
    outcome = rows[1]["outcome"]
    assert outcome["name"] == "Completed"
    fields = outcome["fields"]
    assert fields["code"] == code
    assert fields["stdout_truncated"] == (mode in ("big", "flood"))
    assert fields["stderr_truncated"] == (mode == "flood")
    if mode == "stderr":
        assert bytes.fromhex(fields["stderr_hex"]) == b"to stderr\n"


for mode, code in [("stderr", 0), ("one", 1), ("seven", 7), ("ten", 10), ("e255", 255),
                   ("big", 0), ("flood", 0), ("hang", None)]:
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp), mode, code)
        print("PASS", mode)
