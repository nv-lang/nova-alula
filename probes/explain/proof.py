"""Cross-check the real CLI against inspect and a hand-written transition table."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
CLI = Path(sys.argv[1]).resolve(strict=True)
SECRET = "payload-not-for-explanations-437"
MACHINE = ROOT / "examples/retry.alula.md"


def call(command, *args, rc=0):
    before = {p: p.read_bytes() for p in work.rglob("*") if p.is_file()}
    proc = subprocess.run([CLI, command, *args], cwd=work, capture_output=True,
                          text=True, timeout=20)
    if command == "explain":
        assert SECRET not in proc.stdout + proc.stderr and "the question" not in proc.stdout + proc.stderr
    assert proc.returncode == rc, (command, proc.returncode, proc.stderr)
    assert before == {p: p.read_bytes() for p in work.rglob("*") if p.is_file()}
    return proc


def step(state, event, machine=MACHINE):
    snapshot.write_text(json.dumps(state))
    incoming.write_text(json.dumps(event))
    args = [machine, snapshot, incoming]
    baseline = json.loads(call("inspect", *args, "--json").stdout)
    report = json.loads(call("explain", *args, "--json").stdout)
    assert report == json.loads(call("explain", *args, "--json").stdout)
    assert report.keys() == {"machine", "before", "after", "checks", "matched_rows", "planned_orders"}
    assert report["before"] == baseline["before"]["state"]
    assert report["after"] == baseline["after"]["state"]
    assert report["matched_rows"] == baseline["matched_rows"]
    assert report["planned_orders"] == [o["kind"] for o in baseline["planned_orders"]]
    text = call("explain", *args).stdout
    for item in report["checks"]:
        assert set(item) == {"row", "outcome"}
        assert item["row"] in text and item["outcome"] in text
    return baseline["after"], [(c["row"], c["outcome"]) for c in report["checks"]]


with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    snapshot, incoming = work / "inst.snapshot", work / "event.json"
    initial = json.loads((ROOT / "probes/inspect/snapshot.json").read_text())
    start = json.loads((ROOT / "probes/inspect/start.json").read_text())
    assert "explain" in call("explain", "--help").stdout
    ask, _ = step(initial, start)
    assert ask["state"] == "Ask"
    outer = {"step": 1, "data": json.dumps({"step": 1, "state": ask})}
    reply = dict(kind="answered", name="answer", request="agent-1", input=SECRET, step=2, at=1001)
    review, checks = step(outer, reply)
    assert review["state"] == "Review"
    assert ("Ask#1", "chosen") in checks and ("Ask#2", "skipped") in checks, checks
    _, checks = step(ask, dict(kind="expired", name="timeout", request="agent-1"))
    assert ("Ask#1", "pattern_false") in checks and ("Ask#2", "chosen") in checks, checks
    accepted, checks = step(review, dict(kind="input", name="accept"))
    assert accepted["state"] == "Accepted" and ("Review#3", "chosen") in checks, checks
    # Change only a condition. Matching the event no longer selects this row.
    changed = work / "changed.alula.md"
    (work / "journal.md").write_bytes((MACHINE.parent / "journal.md").read_bytes())
    changed.write_text(MACHINE.read_text().replace("| signal(accept) |  |", "| signal(accept) | false |"))
    _, checks = step(review, dict(kind="input", name="accept"), changed)
    assert ("Review#3", "guard_false") in checks and ("Review#4", "pattern_false") in checks, checks
    calc = json.loads((ROOT / "examples/calc.alula.json").read_text())
    division = {"op": "/", "left": {"op": "lit", "value": 10},
                "right": {"op": "name", "name": "start"}}
    calc["input"]["invariants"].append({"op": ">", "left": division, "right": {"op": "lit", "value": 0}})
    guarded = work / "calc.alula.json"
    guarded.write_text(json.dumps(calc))
    for value, outcome in ((101, "skipped"), (0, "guard_error")):
        entry = dict(start, input=json.dumps({"start": value, "label": SECRET}))
        _, trace = step(dict(initial, state="Start"), entry, guarded)
        assert ("invariant#1", outcome) in trace, trace
    snapshot.write_text(json.dumps(dict(outer, step=2)))
    assert "invalid snapshot" in call("explain", MACHINE, snapshot, incoming, rc=1).stderr
    call("explain", MACHINE, snapshot, rc=2)
    assert not (work / ".alula").exists()
    print("PASS explain parity, skipped vs false guards, redaction, invalid envelope and no writes")
