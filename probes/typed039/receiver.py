"""One local invocation. The parent test controls independent receipt publication."""
import json
import os
import sys
from pathlib import Path
import time

mode, value = sys.argv[1:]
call = json.load(sys.stdin)
with open("calls", "a") as out:
    print(json.dumps(call), file=out, flush=True)
    os.fsync(out.fileno())
if mode == "lost":
    sys.exit(1)
if mode == "exit":
    sys.exit(255)
key = "0"*64 if mode == "wrong" else call["key"]
answer = json.dumps(dict(key=key, response=json.dumps(dict(result=True if mode == "bool" else value))))
if mode == "crash":
    directory = Path("receipts")
    temporary = directory / "pending"
    with temporary.open("x") as f:
        f.write(answer)
        f.flush()
        os.fsync(f.fileno())
    temporary.rename(directory / (key + ".json"))
    fd = os.open(directory, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    Path("committed").touch()
    for _ in range(500):
        if Path("release").exists():
            break
        time.sleep(0.01)
    sys.exit(1)
print(answer)
