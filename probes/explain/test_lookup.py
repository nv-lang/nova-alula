"""Checks of probes/explain/lookup.py (Python stdlib only).

Run from the repository root: python3 -I probes/explain/test_lookup.py

The unit checks build replays by hand. The real checks run inspect and explain of a built CLI on the
histories of probes/compare/; set ALULA_CLI to choose it, otherwise target/alula or ../final-cli191
is used, and the checks are skipped when neither exists.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools"))

import lookup  # noqa: E402

TOOL = HERE / "lookup.py"
SECRET = "hunter2-secret-question"
RETRY = ROOT / "probes" / "compare" / "history.json"
AUTHORITY = ROOT / "probes" / "compare" / "authority" / "history.json"


def cli():
    given = os.environ.get("ALULA_CLI")
    if given:
        return given
    for candidate in (ROOT / "target" / "alula", ROOT.parent / "final-cli191"):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def snap(state, **data):
    return {"state": state, "started": True, "input": {"$record": "Input", "fields": {}},
            "data": {"$record": "Data", "fields": data}}


def step(*results):
    """Replay results as lookup.replay_to returns them: (before, after, checks, binding) tuples."""
    return [{"index": i, "status": "replayed", "report": {"machine": "M", "transition": "go", "before": b, "after": a,
                                                           "matched_rows": [], "planned_orders": [{"kind": "save"}]},
             "explained": {"checks": checks}, "binding": binding[0] if binding else None}
            for i, (b, a, checks, *binding) in enumerate(results)]


CHECKS = [{"row": "S#1", "outcome": "chosen"}, {"row": "S#2", "outcome": "skipped"}]


class Lookup(unittest.TestCase):
    def document(self, events, initial, **extra):
        document = {"format": "alula-compare-history", "version": 1, "initial": initial, "events": events,
                    "versions": {"old": {}, "new": {}}}
        document.update(extra)
        return document

    def test_cause_is_the_latest_step_that_changed_the_fact(self):
        initial = {"state": "Ask", "started": False, "input": None, "data": None}
        events = [{"event": {"kind": "input", "name": "start"}}, {"event": {"kind": "input", "name": "note"}}]
        results = step((initial, snap("Ask", notes=0), []),
                       (snap("Ask", notes=0), snap("Ask", notes=1), CHECKS))
        report, code = lookup.lookup(self.document(events, initial), results, 1)
        self.assertEqual(report["status"], "explained")
        self.assertEqual(report["before"], "Ask")
        self.assertEqual({c["fact"]: (c["origin"], c["origin_kind"]) for c in report["causes"]},
                         {"state": ("initial", "snapshot"), "data.notes": (0, "created")})
        self.assertEqual(report["checks"], CHECKS)
        self.assertEqual(report["not_evaluated"], [{"row": "S#2", "outcome": "skipped"}])
        self.assertEqual(report["gaps"], [])
        self.assertEqual(code, 0)
        self.assertEqual(report["verification"], {"recorded": False, "mismatches": []})

    def test_first_step_and_facts_of_the_snapshot_are_gaps(self):
        initial = snap("Review", notes=2)
        events = [{"event": {"kind": "input", "name": "note"}}]
        results = step((initial, snap("Review", notes=3), [{"row": "Review#1", "outcome": "guard_true"}]))
        report, code = lookup.lookup(self.document(events, initial), results, 0)
        causes = {c["fact"]: (c["origin"], c["origin_kind"]) for c in report["causes"]}
        self.assertEqual(causes["state"], ("initial", "snapshot"))
        self.assertEqual(causes["data.notes"], ("initial", "snapshot"))
        self.assertEqual([g["fact"] for g in report["gaps"] if g["kind"] == "fact_before_history"], ["data.notes"])
        self.assertEqual(code, 3)

    def test_response_names_the_send_step_and_the_party(self):
        initial = snap("Ask")
        events = [{"event": {"kind": "input", "name": "start"}},
                  {"event": {"kind": "answered", "name": "answer"}, "response_to": {"send": 0, "party": "agent", "input": SECRET}}]
        results = step((initial, snap("Ask"), []), (snap("Ask"), snap("Review"), [{"row": "Ask#1", "outcome": "chosen"}]))
        report, code = lookup.lookup(self.document(events, initial), results, 1)
        self.assertIn({"fact": "request", "origin": 0, "origin_kind": "step", "party": "agent"}, report["causes"])
        self.assertEqual((report["gaps"], code), ([], 0))
        self.assertNotIn(SECRET, json.dumps(report))

    def test_truncated_history_and_recorded_mismatch(self):
        initial = snap("Ask")
        events = [{"event": {"kind": "input", "name": "start"}, "recorded": {"state": "Other"}}]
        results = step((initial, snap("Ask"), [{"row": "Ask#1", "outcome": "guard_error"}]))
        report, code = lookup.lookup(self.document(events, initial, recorded_steps=3), results, 0)
        self.assertEqual([g["kind"] for g in report["gaps"]], ["condition_error", "history_truncated"])
        self.assertEqual(report["verification"], {"recorded": True, "mismatches": [{"step": 0, "recorded": "Other", "replayed": "Ask"}]})
        self.assertEqual(code, 1)

    def test_target_after_an_incomplete_step_is_not_reached(self):
        initial = snap("Ask")
        events = [{"event": {"kind": "input", "name": "start"}}]
        results = [{"index": 0, "status": "incomplete", "reason": "send_not_open", "binding": True}]
        report, code = lookup.lookup(self.document(events, initial), results, 0)
        self.assertEqual((report["status"], code), ("not_reached", 3))
        self.assertEqual(report["gaps"], [{"kind": "response_unbound", "reason": "send_not_open", "step": 0}])
        results = [{"index": 0, "status": "incomplete", "reason": "inspect_exit_1"}]
        report, _ = lookup.lookup(self.document(events, initial), results, 0)
        self.assertEqual(report["gaps"][0]["kind"], "not_reached")

    def test_fields_of_reads_state_input_and_data_only(self):
        self.assertEqual(lookup.fields_of({"state": "S", "started": True, "input": None, "data": {"$record": "Data", "fields": {"a": 1}}}),
                         {"state": "S", "data.a": 1})


class Tool(unittest.TestCase):
    def run_tool(self, *args):
        return subprocess.run([sys.executable, "-I", str(TOOL), *map(str, args)], cwd=ROOT,
                              capture_output=True, text=True, timeout=120)

    def test_refusals_before_any_replay(self):
        for args in ((), ("--history", RETRY), ("--history", RETRY, "--step", "9"),
                     ("--history", RETRY, "--step", "0", "--cli", "/nonexistent/alula"),
                     ("--history", RETRY, "--step", "0", "--side", "other")):
            with self.subTest(args=args):
                proc = self.run_tool(*args)
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertEqual(proc.stdout, "")

    def test_history_without_machine_paths_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            path.write_text('{"format": "alula-compare-history", "version": 1, "initial": {"state": "Ask"}, '
                            '"versions": {"old": {"sha256": "%s"}, "new": {"sha256": "%s"}}, '
                            '"events": [{"event": {"kind": "input", "name": "start"}}]}'
                            % ("0" * 64, "0" * 64))
            proc = self.run_tool("--history", path, "--step", "0", "--cli", sys.executable)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("path is missing", proc.stderr)

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_unevaluated_rows_are_listed_apart_and_are_not_gaps(self):
        proc = self.run_tool("--history", RETRY, "--side", "old", "--step", "2", "--cli", cli())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["format"], "alula-explain-lookup")
        self.assertEqual((report["event"], report["before"], report["after"], report["matched_rows"]),
                         ({"kind": "input", "name": "note"}, "Review", "Review", ["Review#1"]))
        self.assertEqual(report["checks"][1], {"row": "Review#1", "outcome": "chosen"})
        self.assertEqual(report["not_evaluated"], [{"row": f"Review#{n}", "outcome": "skipped"} for n in (2, 3, 4)])
        self.assertEqual(report["gaps"], [])
        causes = {c["fact"]: (c["origin"], c["origin_kind"]) for c in report["causes"]}
        self.assertEqual(causes["state"], (1, "step"))
        self.assertEqual(causes["data.reply"], (1, "step"))
        self.assertEqual(causes["data.notes"], (0, "created"))
        self.assertEqual(report["verification"], {"recorded": False, "mismatches": []})
        self.assertNotIn('"look"', proc.stdout)
        self.assertNotIn("the question", proc.stdout)

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_first_step_and_response_have_no_gap(self):
        for side, index in (("old", "0"), ("new", "1")):
            with self.subTest(side=side, index=index):
                proc = self.run_tool("--history", RETRY, "--side", side, "--step", index, "--cli", cli())
                self.assertEqual(proc.returncode, 0, proc.stderr)
                report = json.loads(proc.stdout)
                self.assertEqual(report["gaps"], [])
        proc = self.run_tool("--history", RETRY, "--side", "old", "--step", "1", "--cli", cli())
        report = json.loads(proc.stdout)
        self.assertEqual({"fact": "request", "origin": 0, "origin_kind": "step", "party": "agent"}, report["causes"][-1])
        self.assertIn({"row": "Ask#1", "outcome": "chosen"}, report["checks"])
        self.assertNotIn({"row": "Ask#2", "outcome": "guard_false"}, report["checks"])

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_unbound_response_is_not_reached(self):
        proc = self.run_tool("--history", AUTHORITY, "--side", "old", "--step", "2", "--cli", cli())
        self.assertEqual(proc.returncode, 3, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["status"], "not_reached")
        self.assertEqual(report["gaps"], [{"kind": "response_unbound", "reason": "send_not_open", "step": 2}])
        self.assertNotIn("Created", proc.stdout)

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_service_step_is_explained_on_the_new_version(self):
        proc = self.run_tool("--history", AUTHORITY, "--side", "new", "--step", "2", "--cli", cli())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual((report["before"], report["after"]), ("Verify", "Done"))
        self.assertEqual(report["planned_orders"], ["finish", "save"])
        self.assertEqual(report["gaps"], [])
        self.assertNotIn("draft-117", proc.stdout)

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_recorded_mismatch_truncated_history_and_snapshot_facts(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            document = json.loads(AUTHORITY.read_text())
            document["recorded_steps"] = 5
            document["initial"] = {"state": "Propose", "started": True, "input": {"$record": "Input", "fields": {}},
                                   "data": {"$record": "Data", "fields": {"archive_attempt": 0, "branch_attempt": 1}}}
            document["events"][0]["recorded"] = {"state": "Occupied"}
            for name in ("deploy-v1.alula.md", "registry-v1.md", "deploy-v2.alula.md", "registry-v2.md"):
                (work / name).write_bytes((AUTHORITY.parent / name).read_bytes())
            path = work / "history.json"
            path.write_text(json.dumps(document))
            proc = self.run_tool("--history", path, "--side", "new", "--step", "0", "--cli", cli())
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report["verification"]["mismatches"], [{"step": 0, "recorded": "Occupied", "replayed": "Propose"}])
            kinds = sorted(g["kind"] for g in report["gaps"])
            self.assertEqual(kinds, ["fact_before_history", "fact_before_history", "history_truncated"])
            causes = {c["fact"]: c["origin_kind"] for c in report["causes"]}
            self.assertEqual(causes, {"state": "snapshot", "data.archive_attempt": "snapshot", "data.branch_attempt": "snapshot"})

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_stale_pin_is_refused_and_inputs_do_not_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for name in ("deploy-v1.alula.md", "registry-v1.md", "deploy-v2.alula.md", "registry-v2.md"):
                (work / name).write_bytes((AUTHORITY.parent / name).read_bytes())
            document = json.loads(AUTHORITY.read_text())
            document["versions"]["old"]["sha256"] = hashlib.sha256((work / "deploy-v1.alula.md").read_bytes() + b"\n").hexdigest()
            path = work / "history.json"
            path.write_text(json.dumps(document))
            before = {p.name: p.read_bytes() for p in work.iterdir()}
            proc = self.run_tool("--history", path, "--side", "old", "--step", "0", "--cli", cli())
            self.assertEqual(proc.returncode, 2)
            self.assertIn("sha256", proc.stderr)
            self.assertEqual(before, {p.name: p.read_bytes() for p in work.iterdir()})


if __name__ == "__main__":
    unittest.main()
