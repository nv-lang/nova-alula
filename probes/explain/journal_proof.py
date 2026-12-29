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

    def native(expected):
        def capture():
            return {p.relative_to(instance): p.read_bytes() if p.is_file() else None
                    for p in instance.rglob("*")}

        before = capture()
        call = subprocess.run([cli, "lineage", instance, "--step", str(step), "--json"],
                              cwd=root, capture_output=True, timeout=30)
        assert capture() == before
        assert b"PRIVATE_TRACE" not in call.stdout + call.stderr
        assert call.returncode == expected, (expected, call.returncode)
        actual = json.loads(call.stdout)
        if expected == 0:
            for key, value in report.items():
                assert actual[key] == value, key
        else:
            assert actual["gap"]

    native(0)
    assert b"".join(lines) == events.read_bytes()
    i = report["request_sent"]["line"] - 1
    for replacement in ([], [lines[i], lines[i]]):
        events.write_bytes(b"".join(lines[:i] + replacement + lines[i+1:]))
        assert lookup(instance, step)[1] == 3
        native(3)
    events.write_bytes(b"".join(lines)[:-1])
    assert lookup(instance, step)[1] == 3
    native(3)
    for row in records:
        row["trace"] = "PRIVATE_TRACE"
    events.write_bytes(b"".join(json.dumps(r).encode() + b"\n" for r in records))
    native(3)
    events.write_bytes(b"".join(lines))
    native(0)
    print("PASS native timer lineage, missing, duplicate, foreign and torn evidence")
