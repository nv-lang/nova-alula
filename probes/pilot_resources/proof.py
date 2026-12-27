"""Local Linux proof of reservation fencing and bounded file reads."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve(strict=True)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)

    def call(op, name, *args):
        return subprocess.check_output(
            [binary, op, root, name, *map(str, args)], timeout=4, text=True
        ).rstrip("\n")

    def contender(owner):
        for _ in range(100):
            outcome = call("take", owner, 0)
            if outcome != "unavailable":
                return outcome
            time.sleep(.02)
        raise RuntimeError("reservation lock remained unavailable")

    owners = [f"caller-{i}" for i in range(12)]
    with ThreadPoolExecutor(max_workers=len(owners)) as pool:
        results = list(pool.map(contender, owners))
    assert results.count("taken 1") == 1 and results.count("busy 1") == 11, results
    winner = owners[results.index("taken 1")]
    assert call("take", winner, 0) == "taken 1"
    assert call("release", winner, 1) == "released 1"
    assert call("release", winner, 1) == "released 1"
    assert call("take", winner, 0) == "stale 1"

    with subprocess.Popen([binary, "crash", root, "successor", "1"]) as worker:
        try:
            until = time.monotonic() + 4
            while time.monotonic() < until:
                pid, status = os.waitpid(worker.pid, os.WNOHANG | os.WUNTRACED)
                if pid:
                    assert os.WIFSTOPPED(status), status
                    break
                time.sleep(.02)
            else:
                raise RuntimeError("durable reservation checkpoint not reached")
        finally:
            if worker.poll() is None:
                worker.kill()
                worker.wait(timeout=4)
    assert call("take", "successor", 1) == "taken 2"
    assert call("release", winner, 1) == "stale 2"
    assert call("take", "third", 2) == "busy 2"
    assert call("release", "successor", 2) == "released 2"
    print("PASS 12 contenders, lost claim response, retry and stale release")

    (root / "events").write_text("0123456789")
    (root / "alias").symlink_to(root / "events")
    (root / "sub").mkdir()
    os.mkfifo(root / "pipe")
    assert call("read", "events", 3, 4) == "3456"
    assert call("read", "events", 9, 4) == "9"
    assert call("read", "events", 10, 4) == ""
    for name in ("alias", "sub", "pipe", "..", "../events", "sub/events", "/etc/passwd"):
        assert call("read", name, 0, 4) == "refused", name
    for offset, limit in ((-1, 4), (0, 0), (0, 65537)):
        assert call("read", "events", offset, limit) == "refused"
    print("PASS file window, EOF, limits, traversal, link, directory and FIFO refusal")
