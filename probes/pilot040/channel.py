"""Linux Oracle 021 transport probe only. Run this client inside nova-heavy-slot."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def confirmed(rc, raw, run_id, name, roots):
    if not run_id or not name or not roots or not all(roots) or any(not 33 <= ord(c) <= 126 for c in run_id):
        return False
    if rc != 1 or len(raw) > 4096 or b"\r" in raw or raw.count(b"\n") != 1 or not raw.endswith(b"\n"):
        return False
    try:
        event = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        return False
    if not isinstance(event, dict):
        return False
    for key in ("schema", "discovered_files", "selected", "started"):
        if type(event.get(key)) is not int:
            return False
    count = event["discovered_files"]
    return count > 0 and event == dict(event="selection_empty", schema=1, run_id=run_id,
                                       filter=name, roots=roots, discovered_files=count,
                                       selected=0, started=0)


def probe(nova, source):
    dirs = ["spec_tests", "std"]
    roots = [str(source / d) for d in dirs]
    name = "AbsentPilot" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as home:
        for extra in ([], ["--skip", "AnotherName"]):
            rid = uuid.uuid4().hex
            read, write = os.pipe()
            try:
                try:
                    p = subprocess.run([nova, "test", *dirs, "--filter", name,
                                        "--selection-events-fd", str(write), "--run-id", rid, *extra],
                                       cwd=source, pass_fds=(write,), timeout=180, capture_output=True,
                                       env=dict(PATH="/usr/bin:/bin", NOVA_HOME=home, TMPDIR=os.environ["TMPDIR"]))
                finally:
                    os.close(write)
                os.set_blocking(read, False)
                raw = os.read(read, 4097)
                assert os.read(read, 1) == b""
            finally:
                os.close(read)
            assert p.returncode == 1 and name.encode() in p.stderr, p.stderr[-500:]
            if extra:
                assert not raw, raw
                print("PASS ambiguous skip: no event")
                continue
            assert confirmed(p.returncode, raw, rid, name, roots), (raw, p.stderr[-500:])
            assert json.loads(raw)["discovered_files"] > 1000
            assert not confirmed(0, raw, rid, name, roots)
            assert not confirmed(1, raw, rid + "x", name, roots)
            assert not confirmed(1, raw, rid, name + "x", roots)
            assert not confirmed(1, raw, rid, name, roots[::-1])
            assert confirmed(1, raw.rjust(4096), rid, name, roots)
            for bad in (b"", raw[:-1], raw * 2, raw.rjust(4097), raw[:-1] + b"\r\n",
                        p.stderr, b'{"schema":1,' + raw[1:]):
                assert not confirmed(1, bad, rid, name, roots)
            print("PASS one event, two roots, discovered", json.loads(raw)["discovered_files"])


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        sys.exit("nova-heavy-slot --targeted python3 -IB channel.py NOVA ORACLE_SOURCE")
    probe(*(Path(arg).resolve(strict=True) for arg in sys.argv[1:]))
