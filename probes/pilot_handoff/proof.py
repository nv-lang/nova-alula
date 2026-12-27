"""Inject real process loss around a local, counted successor transport."""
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

    def session(name):
        directory = root / name
        directory.mkdir()
        (directory / "claims").mkdir()
        (directory / "delivery").mkdir()
        return directory

    def send(directory, owner="intent", body="pinned-target", point="normal"):
        return subprocess.check_output(
            [binary, directory, "first", owner, body, point], timeout=5
        ).decode().strip()

    def kill_at(directory, point):
        with subprocess.Popen([binary, directory, "first", "intent", "pinned-target", point]) as child:
            try:
                until = time.monotonic() + 5
                while time.monotonic() < until:
                    pid, status = os.waitpid(child.pid, os.WUNTRACED | os.WNOHANG)
                    if pid:
                        assert os.WIFSTOPPED(status), status
                        break
                    time.sleep(.01)
                else:
                    raise RuntimeError(f"checkpoint {point} not reached")
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)

    def effects(directory):
        path = directory / "transport"
        return path.read_bytes().splitlines() if path.exists() else []

    for point, after, count in (("after-claim", "sent", 1),
                                ("after-admit", "unknown", 0),
                                ("after-send", "unknown", 1)):
        directory = session(point)
        kill_at(directory, point)
        assert send(directory, owner="other") == "blocked"
        assert send(directory) == after
        assert send(directory) == after
        assert effects(directory) == [b"first"] * count, point
        assert send(directory, body="different-target") == "conflict"
        print(f"PASS {point}, {count} external handoff(s), no unsafe repeat")

    directory = session("lost-response")
    assert send(directory, point="lost") == "unknown"
    assert send(directory) == "unknown"
    assert effects(directory) == [b"first"]

    directory = session("race")
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda _: send(directory), range(12)))
    assert effects(directory) == [b"first"], results
    assert "sent" in results and send(directory) == "sent", results
    assert send(directory, body="different-target") == "conflict"
    print("PASS lost response, twelve concurrent replays and body conflict")
