"""The program of one check of the proof: `python3 -I check.py <mode>`. The ledger OUT grows by one line per launch."""
import os
import sys
import time
from pathlib import Path

mode = sys.argv[1]
with open(os.environ["OUT"], "a") as ledger:
    ledger.write(mode + "\n")
print("ok")
if mode in ("seven", "e255"):
    print("exit", file=sys.stderr)
elif mode in ("stderr", "both"):
    print("to stderr", file=sys.stderr)
elif mode == "big":
    sys.stdout.write("x" * 4096)
elif mode == "flood":
    sys.stdout.write("o" * 4096)
    sys.stderr.write("e" * 4096)
elif mode == "hang":
    # Waits for the file RELEASE of the host; the timeout of the executor refuses the check.
    limit = time.monotonic() + 60
    while not (Path(os.environ["ROOT"]) / "release").exists():
        if time.monotonic() > limit:
            sys.exit(99)
        time.sleep(0.01)
sys.exit({"one": 1, "ten": 10, "seven": 7, "e255": 255}.get(mode, 0))
