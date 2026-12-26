"""Linux crash test for committing the cursor and count together."""
import os
from pathlib import Path
import time
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    events = root / "events"
    snapshot = root / "snapshot"

    def run(stage="normal"):
        subprocess.run([binary, root, stage], check=True, timeout=5)

    def crash(stage):
        with subprocess.Popen([binary, root, stage]) as worker:
            try:
                until = time.monotonic() + 5
                while True:
                    pid, status = os.waitpid(worker.pid, os.WUNTRACED | os.WNOHANG)
                    if pid:
                        break
                    if time.monotonic() >= until:
                        raise RuntimeError("checkpoint timed out")
                    time.sleep(.01)
                if pid != worker.pid or not os.WIFSTOPPED(status):
                    raise RuntimeError(f"checkpoint not reached: {status}")
            finally:
                if worker.poll() is None:
                    worker.kill()
                    worker.wait(timeout=5)

    events.write_bytes(b'1\n"\xd1')
    run()
    assert snapshot.read_text() == "2 1"
    with events.open("ab") as stream:
        stream.write(b'\x8f"\r\n')
    crash("before")
    assert snapshot.read_text() == "2 1"
    crash("after")
    expected = f"{events.stat().st_size} 2"
    assert snapshot.read_text() == expected
    run()
    run()
    assert snapshot.read_text() == expected
    print("PASS partial UTF-8, crash before and after commit, repeated resume")
