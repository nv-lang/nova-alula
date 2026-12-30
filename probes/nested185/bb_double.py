#!/usr/bin/env -S python3 -IS
"""Isolated double of two read-only bb commands. No real bb, service or network.

Set BB_CLI to the absolute path of a private executable copy. The double reads its
siblings status.json and events.json and appends every argv to calls.jsonl.
It is a test fixture; it authenticates nothing.

    bb status --json                             -> bytes of status.json
    bb thread log --self --after-seq N --limit 1 --json
                                                 -> the first event with seq > N

events.json is a list of event objects, each with an integer "seq". The log
answer is a bare array with at most one event after N.
The argument order above is fixed. Any other argv is recorded and fails.

Exit codes: 0 answered, 2 unknown argv, 3 missing or malformed fixture.
"""
import json
import os
from pathlib import Path
import re
import sys

LOG = re.compile(r"^thread log --self --after-seq ([0-9]+) --limit 1 --json$")
LIMIT = 16777216


def load(home, name):
    path = home / name
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > LIMIT:
            raise ValueError("not a regular fixture file")
        return path.read_bytes()
    except (OSError, ValueError) as e:
        raise ValueError(f"{name}: {e}") from None


def answer(home, argv):
    if argv == ["status", "--json"]:
        return load(home, "status.json")
    m = LOG.match(" ".join(argv)) if argv and argv[0] == "thread" else None
    if not m:
        return None
    after = int(m.group(1))
    try:
        events = json.loads(load(home, "events.json"))
        items = [e for e in events
                 if isinstance(e, dict) and type(e.get("seq")) is int and e["seq"] > after]
    except ValueError as e:
        raise ValueError(f"events.json: {e}") from None
    return json.dumps(items[:1], separators=(",", ":")).encode()


def main():
    home = Path(os.path.realpath(__file__)).parent
    argv = sys.argv[1:]
    # Every launch is ledgered, including one with wrong argv. One frame per append.
    try:
        fd = os.open(home / "calls.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "ab", buffering=0) as ledger:
            ledger.write(json.dumps(argv).encode() + b"\n")
            os.fsync(ledger.fileno())
    except OSError as e:
        print(f"bb double: calls.jsonl: {e}", file=sys.stderr)
        return 3
    try:
        out = answer(home, argv)
    except ValueError as e:
        print(f"bb double: {e}", file=sys.stderr)
        return 3
    if out is None:
        print(f"bb double: unsupported argv {json.dumps(argv)}", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(out + b"\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
