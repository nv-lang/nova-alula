"""Exercise deployment assignment in independent POSIX processes."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def digest(s):
    return sha256(s.encode()).hexdigest()


def proof(binary, directory):
    def call(*args):
        return subprocess.check_output([binary, *map(str, args)], cwd=directory,
                                       timeout=10, text=True).strip()

    def change(percent, previous):
        result = call("change", percent, previous)
        assert result.startswith("revision "), result
        return result.split()[1]

    first = change(10000, "")
    assert call("change", 0, first, first.split(":")[0]) == "error policy review required"
    proc = subprocess.Popen([binary, "hold", "10000", first, "lost", "input"], cwd=directory)
    try:
        until = time.monotonic() + 10
        while not (directory / ("assignment-" + digest("lost"))).exists():
            assert time.monotonic() < until and proc.poll() is None
            time.sleep(.005)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=10)
    assert proc.returncode == -9
    rollback = change(0, first)
    assert call("open", 0, rollback, "lost", "input") == "assigned new true"
    assert call("open", 0, rollback, "fresh", "input") == "assigned old false"
    for mode, intent in [("changed", "input"), ("missing", "input"), ("open", "other")]:
        assert call(mode, 0, rollback, "lost", intent).startswith("error intent conflict")
    assert call("open", 10000, first, "late", "input") == "error stale rollout revision"
    again = change(10000, rollback)
    assert again != first
    assert call("change", 0, first) == "error stale rollout revision"
    assert call("open", 0, rollback, "fresh", "input") == "assigned old true"
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: call("open", 10000, again, "race", "input"), range(24)))
    assert results.count("assigned new false") == 1, results
    assert set(results) <= {"assigned new true", "assigned new false", "error rollout unavailable or busy"}
    rev = change(2500, again)
    chosen = set()
    for i in range(32):
        key = str(i)
        bucket = int(digest(f"bucket-v1:{digest('test')}:{digest(key)}")[:8], 16) % 10000
        expected = "new" if bucket < 2500 else "old"
        chosen.add(expected)
        assert call("open", 2500, rev, key, "input") == f"assigned {expected} false"
    assert chosen == {"old", "new"}
    print("PASS rollout assignment, lost response, rollback, CAS, authority, concurrency and buckets")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        proof(str(Path(sys.argv[1]).resolve()), Path(root))
