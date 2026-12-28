"""Kill an owner after the receiver appends the final effect and before settlement."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve(strict=True)


def run(root):
    return subprocess.check_output([binary], cwd=root, text=True, timeout=30).splitlines()


def effects(root):
    return [int(line.split()[0]) for line in (root / "receiver").read_text().splitlines()]


def prove(root):
    hold = root / "hold"
    hold.touch()
    child = subprocess.Popen([binary], cwd=root)
    try:
        until = time.monotonic() + 30
        while not (root / "receiver").exists() or len(effects(root)) < 98:
            assert child.poll() is None and time.monotonic() < until
            time.sleep(.01)
        assert run(root) == ["error batch unavailable or busy"]
    finally:
        child.kill()
        child.wait(timeout=10)
        hold.unlink()
    assert effects(root) == list(range(97)) + [99]
    changed = root / "changed"
    changed.touch()
    assert run(root) == ["error batch manifest changed"]
    changed.unlink()
    result = run(root)
    assert result[0] == "admitted 2", result[:3]
    assert result[1:98] == [f"{i} 1 accepted-{i}" for i in range(97)]
    assert result[98:] == ["97 2 accepted-97", "98 2 accepted-98", "99 1 unknown"]
    assert run(root) == ["admitted 0", *result[1:]]
    (root / "receipt").touch()
    (root / "wrong").touch()
    assert run(root) == ["error unbound batch confirmation"]
    (root / "wrong").unlink()
    final = run(root)
    assert final == ["admitted 0", *result[1:-1], "99 1 accepted-99"]
    (root / "receipt").unlink()
    assert run(root) == final
    assert effects(root) == list(range(97)) + [99, 97, 98]
    journal = (root / "batch.journal").read_text().splitlines()
    assert sum(line.startswith("admit ") for line in journal) == 102
    assert sum(line.startswith("resolved ") for line in journal) == 1
    print("PASS SIGKILL, contention, 97 preserved, 2 recovered, 1 reconciled, 102 admissions, 100 effects")


with tempfile.TemporaryDirectory() as work:
    prove(Path(work))
with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    (root / "deny").touch()
    assert run(root)[0] == "admitted 100"
    assert run(root)[0] == "admitted 2"
    (root / "deny").unlink()
    assert run(root)[0] == "admitted 0"
    assert len(effects(root)) == 98
    print("PASS refusal budget survives restart")
