"""Verify progress from real post-start snapshots, with no external effects."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve(strict=True)
root = Path(__file__).resolve().parent


def run(expected, *args):
    p = subprocess.run([cli, *args, "--json"], cwd=work, capture_output=True, timeout=60)
    assert p.returncode == expected, (args, p.returncode, p.stderr, p.stdout[:400])
    return json.loads(p.stdout)


with tempfile.TemporaryDirectory() as work:
    initial = Path(work) / "initial.json"
    initial.write_text(json.dumps(dict(state="Ask", started=False, input=None, data=None)))
    event = Path(work) / "event.json"
    event.write_text(json.dumps(dict(kind="input", name="start", step=1, at=1000)))
    for name in ("bounded", "endless", "growing"):
        source = "endless" if name == "growing" else name
        machine = root / (source + ".alula.md")
        scenario = root / (source + "-scenario.json")
        if name == "growing":
            text = machine.read_text(encoding="utf-8")
            assert text.count("| same |  |") == 1
            machine = Path(work) / "growing.alula.md"
            machine.write_text(text.replace("| same |  |", "| same | yes |"), encoding="utf-8")
        start = run(0, "inspect", machine, initial, event)
        assert start["after"] == json.loads(scenario.read_text())["start"], start
        args = ["verify", machine, "--scenario", scenario, "--budget-steps", "12", "--repeat", "2"]
        report = run({"bounded": 0, "endless": 1, "growing": 2}[name], *args, "--progress")
        assert report["evidence"]["identical"], report
        witness = report["counterexample"]
        if name == "bounded":
            assert report["verdict"] == "verified" and not report["cutoff"] and witness is None
        elif name == "growing":
            assert report["verdict"] == "inconclusive" and report["cutoff"] == ["steps"] and witness is None
        else:
            assert run(0, *args)["verdict"] == "verified"
            assert witness["kind"] == "cycle" and witness["goal_from_cycle"] == "reachable"
            assert [e["matched_rows"] for e in witness["cycle"]] == [["Ask#2"]]
            assert [e["label"] for e in witness["escape"]] == ["answer"]
            assert all(o["kind"] != "send" for e in witness["cycle"] for o in e["orders"])
        print(name, report["verdict"])
