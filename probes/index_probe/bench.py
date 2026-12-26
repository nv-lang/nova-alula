"""One query per intention on a clean, complete, immutable journal."""
import subprocess
import sys
import tempfile
from pathlib import Path

print("entries mode journal_bytes_read seconds peak_KiB", flush=True)
for n in (1, 100, 1024):
    with tempfile.TemporaryDirectory() as root:
        path = Path(root, "inst.journal")
        path.write_bytes("".join(
            f"intend i{i}\nadmit i{i}\ndue i{i} {i} g\ndone i{i} applied ok\n"
            for i in range(n)).encode())
        for mode, scans in (("index", 1), ("full", n)):
            # One read to repair the tail, one to load the checked lines.
            logical = 2 * scans * path.stat().st_size
            subprocess.run(["/usr/bin/time", "-f", f"{n} {mode} {logical} %e %M",
                            sys.argv[1], mode, root, str(n)], check=True)
