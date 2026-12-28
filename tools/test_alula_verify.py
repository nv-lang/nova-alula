"""Run against the built Linux CLI; keep every scenario finite and small."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/alula_verify.py"
MACHINE = ROOT / "examples/retry.alula.json"
CLI = Path(sys.argv[1]).resolve(strict=True)
SECRET = "not-for-reporting-989"
EVENTS = [
    dict(label="start", event=dict(kind="input", name="start")),
    dict(label="answer", event=dict(kind="answered", name="answer", request="agent-1", input=SECRET)),
    dict(label="accept", event=dict(kind="input", name="accept")),
    dict(label="reject", event=dict(kind="input", name="reject")),
]


def run(scenario, code, *flags, text=False):
    path = work / "scenario.json"
    path.write_text(json.dumps(scenario))
    start = path.read_bytes()
    command = [CLI, "verify"] if "--native" in sys.argv[2:] else [sys.executable, "-I", SCRIPT, "--cli", CLI]
    result = subprocess.run([*command, MACHINE, "--scenario",
                             path, *flags, *([] if text else ["--json"])],
                            cwd=work, text=True, capture_output=True, timeout=60)
    assert result.returncode == code, (result.returncode, result.stdout, result.stderr)
    assert SECRET not in result.stdout + result.stderr
    assert list(work.iterdir()) == [path] and path.read_bytes() == start
    if code != 3 and not text:
        return json.loads(result.stdout)


with tempfile.TemporaryDirectory() as td:
    work = Path(td)
    scenario = dict(initial="Ask", events=EVENTS, accept=["Accepted"])
    good = dict(scenario, events=EVENTS[:3])
    report = run(good, 0)
    assert report["verdict"] == "verified" and report["summary"]["accept"] == 1
    # Acceptance on one branch cannot compensate for a different stuck branch.
    bad = run(scenario, 1)
    assert bad["counterexample"]["kind"] == "unreachable"
    assert bad["counterexample"]["state"] == "Stopped"
    assert [s["label"] for s in bad["counterexample"]["path"]] == ["start", "answer", "reject"]
    safety = dict(scenario, forbid=[dict(where="row", value="Review#4")])
    proof = run(safety, 1, "--repeat", "2")
    witness = proof["counterexample"]
    assert witness["kind"] == "safety" and witness["length"] == 3
    assert proof["evidence"]["identical"] and len(proof["evidence"]["runs"]) == 2
    assert [s["event_index"] for s in witness["path"]] == [0, 1, 3]
    assert run(dict(scenario, forbid=[dict(where="state", value={"state": "Ask"})]), 1)[
        "counterexample"]["length"] == 0
    assert run(dict(initial="Ask", events=EVENTS, forbid=[dict(where="order", value={"kind": "signal"})]), 0)[
        "summary"]["finished"] == 2
    assert run(dict(scenario, forbid=[dict(where="order", value={"kind": "send"})]), 1)[
        "counterexample"]["length"] == 1
    for limit in ("depth", "steps", "states"):
        report = run(good, 2, "--budget-" + limit, "1")
        assert report["verdict"] == "inconclusive" and limit in report["cutoff"]
    run(good, 2, "--budget-steps", "1", text=True)
    run(dict(initial="Ask", events=EVENTS), 3)
    print("PASS verify real safety, progress on every branch, bounds, shortest trace, repeat and isolation")
