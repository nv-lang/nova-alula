"""Read the same open file after its name is reused by an equal-size replacement."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve(strict=True)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    first, archive = root / "events", root / "sealed"
    first.write_bytes(b"old\x00")
    stamp = first.stat()

    def read(name):
        data = subprocess.check_output([binary, root.as_posix(), name], timeout=5)
        ident, body = data.split(b"\n", 1)
        return ident.rstrip(b"\r"), body

    before = read("events")
    with subprocess.Popen([binary, root.as_posix(), "events", "hold"], stdout=subprocess.PIPE) as held:
        try:
            until = time.monotonic() + 4
            while not (root / "ready").exists():
                if held.poll() is not None or time.monotonic() >= until:
                    raise RuntimeError("open checkpoint did not arrive")
                time.sleep(.02)
            first.rename(archive)
            first.write_bytes(b"new\x00")
            os.utime(first, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            assert first.stat().st_size == archive.stat().st_size
            assert first.stat().st_mtime_ns == archive.stat().st_mtime_ns
            new = read("events")
            assert new[0] != before[0] and new[1] == b"new\x00"
            assert read("sealed") == before
            (root / "go").touch()
            output, _ = held.communicate(timeout=5)
            assert held.returncode == 0
            same, data = output.split(b"\n", 1)
            assert (same.rstrip(b"\r"), data) == before == (before[0], b"old\x00")
        finally:
            if held.poll() is None:
                held.kill()
                held.wait(timeout=5)
    print("PASS held descriptor and sealed archive agree; equal metadata replacement has new identity")
