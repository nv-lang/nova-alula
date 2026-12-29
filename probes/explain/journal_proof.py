"""Check real timer lineage and refuse ambiguous evidence on an isolated copy."""
from pathlib import Path
import json
import runpy
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
lookup = runpy.run_path(str(here / "journal.py"))["explain"]
fixture = here.parent / "deadline"
cli = Path(sys.argv[1]).resolve()

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    def run(*args):
        result = subprocess.run([cli, *args], cwd=root, capture_output=True, timeout=30)
        assert result.returncode == (3 if args[0] == "start" else 0), result.returncode

    run("start", fixture / "deadline.alula.md", "--registry", fixture / "registry.md",
        "--config", fixture / "executor.toml", "--input", fixture / "input.json")
    instance, = (root / ".alula").iterdir()
    run("watch", instance.name)
    events = instance / "inst.events"
    lines = events.read_bytes().splitlines(keepends=True)
    records = list(map(json.loads, lines))
    step = next(r["step"] for r in records if r["event"]["code"] == "machine_finished")
    report, status = lookup(instance, step)
    assert status == 0 and report["request_ordered"]["step"] == report["request_sent"]["step"] < step
    assert b"".join(lines) == events.read_bytes()
    i = report["request_sent"]["line"] - 1
    for replacement in ([], [lines[i], lines[i]]):
        events.write_bytes(b"".join(lines[:i] + replacement + lines[i+1:]))
        assert lookup(instance, step)[1] == 3
    events.write_bytes(b"".join(lines)[:-1])
    assert lookup(instance, step)[1] == 3
    print("PASS timer journal, missing, duplicate and torn evidence")
