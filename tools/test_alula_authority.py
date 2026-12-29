"""Checks of tools/alula_authority.py and tools/alula_markdown.py (Python stdlib only).

Run from the repository root: python3 -I tools/test_alula_authority.py

The unit checks build requirement sets by hand and replay with a fake `alula`. The real checks run
the inspect command of a built CLI on the fixtures of probes/compare/; set ALULA_CLI to choose it,
otherwise target/alula or ../final-cli191 is used, and the checks are skipped when neither exists.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import alula_authority  # noqa: E402
import alula_markdown  # noqa: E402

TOOL = TOOLS / "alula_authority.py"
FIXTURE = ROOT / "probes" / "compare" / "authority"
OLD, NEW = FIXTURE / "deploy-v1.alula.md", FIXTURE / "deploy-v2.alula.md"
HISTORY = FIXTURE / "history.json"
SECRET = "hunter2-secret-payload"


def cli():
    """The CLI the real checks use, or None."""
    given = os.environ.get("ALULA_CLI")
    if given:
        return given
    for candidate in (ROOT / "target" / "alula", ROOT.parent / "final-cli191"):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def replayed(*steps):
    """Replay results as alula_compare.replay returns them: (index, orders) pairs."""
    return [{"index": index, "status": "replayed", "report": {"machine": "M", "planned_orders": orders}}
            for index, orders in steps]


def machine(parties=(), tools=()):
    return {"parties": [{"id": p[0], "kind": p[1]} for p in parties],
            "tools": [{"name": t[0], "class": t[1], "result": None} for t in tools]}


def registry(services=(), tools=()):
    return {"services": [{"id": s[0], "input": s[1], "result": s[2]} for s in services],
            "tools": [{"name": t[0], "reads": t[1], "writes": t[2]} for t in tools]}


class Markdown(unittest.TestCase):
    def test_machine_parties_tools_and_data(self):
        parsed = alula_markdown.parse_machine((FIXTURE / "deploy-v2.alula.md").read_text())
        self.assertEqual([(p["id"], p["kind"], p["counter"]) for p in parsed["parties"]],
                         [("create_branch", "service", "branch_attempt"), ("archive_branch", "service", "archive_attempt")])
        self.assertEqual(parsed["tools"], [{"name": "close_agent_turn", "class": "acting", "result": None}])
        retry = alula_markdown.parse_machine((ROOT / "examples" / "retry.alula.md").read_text())
        self.assertEqual([d["name"] for d in retry["data"]], ["reply", "notes", "rounds", "stop_reason"])
        self.assertEqual(retry["parties"][1]["signals"], "note { content str }, again, accept, reject")

    def test_russian_headings_and_absent_sections(self):
        text = (ROOT / "examples" / "service-ru" / "ask.alula.md").read_text()
        parsed = alula_markdown.parse_machine(text)
        self.assertEqual([(p["id"], p["kind"]) for p in parsed["parties"]], [("lookup", "service")])
        self.assertEqual(alula_markdown.parse_machine("# Machine: X\n\n- alula_version: 0.37\n\n## States\n"), {"parties": [], "tools": [], "data": []})

    def test_tree_source_is_refused_as_not_parsed(self):
        with self.assertRaises(ValueError):
            alula_markdown.parse_machine('{"kind": "machine"}')

    def test_registry_tables(self):
        parsed = alula_markdown.parse_registry((FIXTURE / "registry-v2.md").read_text())
        self.assertEqual([(s["id"], s["input"], s["result"]) for s in parsed["services"]],
                         [("create_branch", "BranchInput", "BranchResult"), ("archive_branch", "ArchiveInput", "ArchiveResult")])
        self.assertEqual(parsed["tools"], [{"name": "close_agent_turn", "reads": "—", "writes": "turns"}])
        self.assertEqual(alula_markdown.parse_registry("# nothing\n"), {"services": [], "tools": []})

    def test_defect_tools_names_the_tool_without_answer(self):
        orders = [{"kind": "journal", "code": "machine_defect", "params": [
            {"name": "kind", "value": "primitive_failed"},
            {"name": "message", "value": ": the host has no answer for the tool close_agent_turn"}]},
            {"kind": "finish", "failure": "NoResult", "text": "defect"}]
        self.assertEqual(alula_markdown.defect_tools(orders), ["close_agent_turn"])
        self.assertEqual(alula_markdown.defect_tools([{"kind": "journal", "code": "noted", "params": []}]), [])


class Requirements(unittest.TestCase):
    def test_orders_become_requirements_with_their_steps(self):
        m = machine([("agent", "agent"), ("files", "service")], [("close", "acting")])
        r = registry([("files", "FilesRequest", "FilesResult")], [("close", "—", "turns")])
        found = alula_authority.requirements(replayed(
            (0, [{"kind": "send", "party": "agent", "input": SECRET, "idle_term": 5000}, {"kind": "save"}]),
            (1, [{"kind": "cancel", "party": "agent"}, {"kind": "send", "party": "files", "input": "x", "idle_term": 0}]),
            (2, [{"kind": "journal", "code": "got_reply", "params": [{"name": "text", "value": SECRET}]},
                {"kind": "finish", "failure": None, "text": SECRET}])), m, r)
        by = {alula_authority.key_of(v): v for v in found.values()}
        self.assertEqual(by[json.dumps(["party", "agent"])]["idle_terms"], [5000])
        self.assertEqual(by[json.dumps(["timer", "agent:5000"])]["steps"], [0])
        self.assertEqual(by[json.dumps(["cancel", "agent"])]["steps"], [1])
        self.assertEqual(by[json.dumps(["service", "files"])], {"kind": "service", "id": "files", "input": "FilesRequest",
                                                                 "result": "FilesResult", "registry_missing": False, "steps": [1]})
        self.assertEqual(by[json.dumps(["journal", "got_reply"])], {"kind": "journal", "id": "got_reply", "steps": [2]})
        self.assertEqual(by[json.dumps(["finish", "response"])]["steps"], [2])
        self.assertEqual(by[json.dumps(["tool", "close"])], {"kind": "tool", "id": "close", "class": "acting", "reads": "—",
                                                            "writes": "turns", "registry_missing": False, "steps": []})
        self.assertNotIn(json.dumps(["timer", "files:0"]), by)
        self.assertNotIn(SECRET, json.dumps(found))

    def test_tool_without_host_answer_is_marked_offline(self):
        m = machine((), [("close", "acting")])
        found = alula_authority.requirements(replayed((0, [
            {"kind": "journal", "code": "machine_defect", "params": [{"name": "message",
                                                                       "value": ": the host has no answer for the tool close"}]}])), m, None)
        tool = found[json.dumps(["tool", "close"])]
        self.assertEqual((tool["steps"], tool["offline"]), ([0], "no_host_answer"))

    def test_service_party_without_registry_record(self):
        found = alula_authority.requirements([], machine([("ghost", "service")]), registry())
        self.assertTrue(found[json.dumps(["service", "ghost"])]["registry_missing"])
        self.assertNotIn("registry_missing", found[json.dumps(["party", "ghost"])])
        self.assertEqual(found[json.dumps(["party", "ghost"])]["service"], None)

    def test_diff_splits_added_removed_and_changed_by_evidence(self):
        old = {json.dumps(["party", "a"]): {"kind": "party", "id": "a", "idle_terms": [5000], "steps": [0]},
               json.dumps(["tool", "t"]): {"kind": "tool", "id": "t", "writes": "—", "steps": []}}
        new = {json.dumps(["party", "a"]): {"kind": "party", "id": "a", "idle_terms": [6000], "steps": [0]},
               json.dumps(["party", "b"]): {"kind": "party", "id": "b", "idle_terms": [], "steps": [1]},
               json.dumps(["tool", "t"]): {"kind": "tool", "id": "t", "writes": "turns", "steps": []},
               json.dumps(["tool", "u"]): {"kind": "tool", "id": "u", "steps": []}}
        changes = alula_authority.diff(old, new)
        self.assertEqual([c["id"] for c in changes["exercised"]["added"]], ["b"])
        self.assertEqual(changes["exercised"]["changed"],
                         [{"requirement": ["party", "a"], "field": "idle_terms", "old": [5000], "new": [6000]}])
        self.assertEqual([c["id"] for c in changes["declared"]["added"]], ["u"])
        self.assertEqual(changes["declared"]["changed"],
                         [{"requirement": ["tool", "t"], "field": "writes", "old": "—", "new": "turns"}])
        self.assertEqual(alula_authority.diff(old, dict(old)), {"exercised": {"added": [], "removed": [], "changed": []},
                                                               "declared": {"added": [], "removed": [], "changed": []}})

    def test_table_changes(self):
        before, after = registry([("a", "I", "R"), ("b", "I", "R")], [("t", "—", "—")]), registry(
            [("a", "I", "S")], [("t", "—", "turns"), ("u", "—", "—")])
        self.assertEqual(alula_authority.table_changes(before["services"], after["services"], ("input", "result")),
                         {"added": [], "removed": ["b"], "changed": ["a"]})
        self.assertEqual(alula_authority.table_changes(before["tools"], after["tools"], ("reads", "writes")),
                         {"added": ["u"], "removed": [], "changed": ["t"]})
        self.assertEqual(alula_authority.table_changes(None, None, ()), {"added": [], "removed": [], "changed": []})


class Tool(unittest.TestCase):
    def run_tool(self, *args, cwd=None):
        if os.environ.get("ALULA_NATIVE_AUTHORITY") == "1":
            words = list(map(str, args))
            if "--cli" in words:
                pos = words.index("--cli")
                self.assertEqual(words[pos + 1], str(cli()))
                del words[pos:pos + 2]
            return subprocess.run([cli(), "authority", *words, "--json"], cwd=cwd or ROOT,
                                  capture_output=True, text=True, timeout=120)
        return subprocess.run([sys.executable, "-I", str(TOOL), *map(str, args)], cwd=cwd or ROOT,
                              capture_output=True, text=True, timeout=120)

    def test_usage_is_refused_before_any_replay(self):
        proc = self.run_tool(OLD, NEW)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("--history", proc.stderr)
        proc = self.run_tool(OLD, NEW, "--history", HISTORY, "--cli", "/nonexistent/alula")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_bad_history_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            path.write_text(json.dumps({"format": "other", "version": 1}))
            proc = self.run_tool(OLD, NEW, "--history", path, "--cli", sys.executable)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("alula-compare-history", proc.stderr)

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_service_and_tool_are_added_by_the_new_version(self):
        proc = self.run_tool(OLD, NEW, "--history", HISTORY, "--cli", cli())
        self.assertEqual(proc.returncode, 1, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["format"], "alula-authority-report")
        exercised = report["changes"]["exercised"]
        self.assertEqual(sorted(r["kind"] for r in exercised["added"]), ["party", "service"])
        self.assertEqual({r["id"] for r in exercised["added"]}, {"archive_branch"})
        self.assertEqual([r["steps"] for r in exercised["added"]], [[1], [1]])
        self.assertEqual([(c["requirement"], c["field"]) for c in exercised["changed"]], [])
        declared = report["changes"]["declared"]
        self.assertEqual([(r["kind"], r["id"], r["writes"], r["steps"]) for r in declared["added"]],
                         [("tool", "close_agent_turn", "turns", [])])
        self.assertEqual(report["registry"], {"changed": True, "services": {"added": ["archive_branch"], "removed": [], "changed": []},
                                              "tools": {"added": [], "removed": [], "changed": ["close_agent_turn"]}})
        self.assertEqual(report["incomplete"]["old"], "send_not_open")
        self.assertIsNone(report["incomplete"]["new"])
        self.assertEqual(exercised["removed"], [])
        self.assertFalse(report["incomplete"]["removals_proven"])
        self.assertEqual(report["summary"]["evidence"], "incomplete")
        self.assertEqual({r["kind"] for r in report["required"]["old"]}, {"party", "service", "timer", "finish"})
        self.assertNotIn(SECRET, proc.stdout)
        self.assertNotIn("draft-117", proc.stdout)
        self.assertNotIn("expected-sha", proc.stdout)

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_same_machine_on_both_sides_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = json.loads(HISTORY.read_text())
            document["versions"]["new"] = dict(document["versions"]["old"])
            same = Path(tmp) / "history.json"
            for name in ("deploy-v1.alula.md", "registry-v1.md", "deploy-v2.alula.md", "registry-v2.md"):
                (Path(tmp) / name).write_bytes((FIXTURE / name).read_bytes())
            same.write_text(json.dumps(document))
            proc = self.run_tool(OLD, OLD, "--history", same, "--cli", cli())
        self.assertEqual(proc.returncode, 3, proc.stderr)  # the third event is not reached: the machine ends
        report = json.loads(proc.stdout)
        self.assertFalse(report["summary"]["changed"])
        self.assertEqual(report["registry"], {"changed": False, "services": {"added": [], "removed": [], "changed": []},
                                              "tools": {"added": [], "removed": [], "changed": []}})
        self.assertEqual(report["summary"]["evidence"], "incomplete")

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_timer_term_change_only(self):
        proc = self.run_tool(ROOT / "examples" / "retry.alula.md", ROOT / "probes" / "compare" / "retry-idle-6000.alula.md",
                             "--history", ROOT / "probes" / "compare" / "history.json", "--cli", cli())
        self.assertEqual(proc.returncode, 1, proc.stderr)
        report = json.loads(proc.stdout)
        exercised = report["changes"]["exercised"]
        self.assertEqual([r["id"] for r in exercised["added"]], ["agent:6000"])
        self.assertEqual([r["id"] for r in exercised["removed"]], ["agent:5000"])
        self.assertEqual(exercised["changed"], [{"requirement": ["party", "agent"], "field": "idle_terms",
                                                 "old": [5000], "new": [6000]}])
        self.assertEqual(report["changes"]["declared"], {"added": [], "removed": [], "changed": []})
        self.assertTrue(report["incomplete"]["removals_proven"])
        self.assertEqual(report["summary"]["evidence"], "complete")
        self.assertNotIn("the question", proc.stdout)

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_stale_pin_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "deploy-v1.alula.md"
            copy.write_bytes(OLD.read_bytes() + b"\n")
            proc = self.run_tool(copy, NEW, "--history", HISTORY, "--cli", cli())
            self.assertEqual(proc.returncode, 2)
            self.assertIn("sha256", proc.stderr)
            self.assertEqual(proc.stdout, "")

    @unittest.skipUnless(cli(), "no alula CLI: set ALULA_CLI")
    def test_real_acting_tool_step_is_reported_as_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            text = NEW.read_text().replace("| response: Created |  |  | Verify |", "| response: Created |  | close_agent_turn() | Verify |")
            (work / "deploy-v3.alula.md").write_text(text)
            document = json.loads(HISTORY.read_text())
            (work / "registry-v1.md").write_bytes((FIXTURE / "registry-v1.md").read_bytes())
            (work / "registry-v2.md").write_bytes((FIXTURE / "registry-v2.md").read_bytes())
            (work / "deploy-v1.alula.md").write_bytes(OLD.read_bytes())
            document["versions"]["new"]["sha256"] = hashlib.sha256((work / "deploy-v3.alula.md").read_bytes()).hexdigest()
            document["versions"]["new"]["path"] = "deploy-v3.alula.md"
            path = work / "history.json"
            path.write_text(json.dumps(document))
            proc = self.run_tool(work / "deploy-v1.alula.md", work / "deploy-v3.alula.md", "--history", path, "--cli", cli())
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report["offline_unavailable"], {"new": [{"tool": "close_agent_turn", "steps": [1]}]})
            tool = next(r for r in report["required"]["new"] if r["kind"] == "tool")
            self.assertEqual((tool["id"], tool["steps"], tool["offline"]), ("close_agent_turn", [1], "no_host_answer"))



if __name__ == "__main__":
    unittest.main()
