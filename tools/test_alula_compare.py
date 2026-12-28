"""Checks of tools/alula_compare.py (Python stdlib only).

Run from the repository root: python3 -I tools/test_alula_compare.py

Unit checks use a fake `alula` that records every call and answers from a table. The real checks run
the inspect command of a built CLI on examples/retry.alula.md; set ALULA_CLI to choose it, otherwise
target/alula or ../final-cli191 is used, and the checks are skipped when neither exists.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOL = Path(__file__).with_name("alula_compare.py").resolve()
ROOT = TOOL.parents[1]
MACHINE = ROOT / "examples" / "retry.alula.md"
REGISTRY = ROOT / "examples" / "registry.md"
JOURNAL = ROOT / "examples" / "journal.md"

INITIAL = {"state": "Ask", "started": False, "input": None, "data": None}
SECRET = "hunter2-secret-reply"

FAKE = '''#!%(python)s
import json, os, sys
TABLES = %(tables)r
log = os.environ["FAKE_LOG"]
with open(log, "a") as out:
    out.write(json.dumps({"args": sys.argv[1:], "event": json.load(open(sys.argv[4])),
                          "snapshot": json.load(open(sys.argv[3]))}) + "\\n")
step = json.load(open(sys.argv[3])).get("step", 0)
rows = TABLES[os.path.basename(sys.argv[2])]
print(json.dumps({"machine": "Fake", "transition": "go", "before": {}, "after": {"step": step + 1},
                  "matched_rows": [], "planned_orders": rows[step] if step < len(rows) else []}))
'''


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pin(source, **extra):
    entry = {"source": source.name, "sha256": sha(source)}
    entry.update(extra)
    return entry


class Compare(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name)
        self.log = self.work / "calls.log"
    def run_tool(self, *args):
        env = dict(os.environ, FAKE_LOG=str(self.log))
        command = [sys.executable, "-I", str(TOOL), *map(str, args)]
        if os.environ.get("ALULA_NATIVE_COMPARE") == "1" and self._testMethodName.startswith("test_real_"):
            index = args.index("--cli")
            command = [args[index + 1], "compare", *args[:index], *args[index + 2:]]
        return subprocess.run(command, cwd=self.work,
                              capture_output=True, text=True, timeout=120, env=env)

    def history(self, events, old, new, initial=INITIAL, **extra):
        document = {"format": "alula-compare-history", "version": 1, "initial": initial,
                    "versions": {"old": old, "new": new}, "events": events}
        document.update(extra)
        path = self.work / "history.json"
        path.write_text(json.dumps(document))
        return path

    def fed_events(self):
        """The event documents the fake CLI received, in order, for the old then the new version."""
        if not self.log.exists():
            return []
        return [json.loads(open(call[4]).read()) for call in map(json.loads, self.log.read_text().splitlines())]

    # ---- fake CLI ----
    def fake(self, tables):
        """Write the fake CLI and one machine file per table; return {name: (path, table)} sources."""
        cli = self.work / "fake.py"
        cli.write_text(FAKE % {"python": sys.executable, "tables": {f"{name}.md": table for name, table in tables.items()}})
        cli.chmod(0o755)
        paths = {}
        for name in tables:
            paths[name] = self.work / f"{name}.md"  # the fake keys tables by this name
            paths[name].write_text(f"# Machine {name}\n")
        return cli, paths

    def calls(self):
        """What the fake CLI received, in order: for the old then the new version."""
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def fed(self):
        """The event documents the fake CLI was fed."""
        return [call["event"] for call in self.calls()]

    SEND = [{"kind": "send", "party": "agent", "input": "q", "idle_term": 5}]
    BINDING = {"request": "agent-1", "send": 0, "party": "agent", "input": "q"}

    def answer(self, request="agent-1", binding=None, kind="answered", **event):
        return {"event": dict(kind=kind, name="x", request=request, **event),
                "response_to": dict(self.BINDING if binding is None else binding, request=request)}

    def test_same_versions_are_same_and_exit_zero(self):
        cli, paths = self.fake({"a": [self.SEND, [{"kind": "save"}]], "b": [self.SEND, [{"kind": "save"}]]})
        path = self.history([{"id": "start", "event": {"kind": "input", "name": "start"}}, self.answer()],
                            pin(paths["a"]), pin(paths["b"]))
        proc = self.run_tool(paths["a"], paths["b"], "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["summary"], {"steps": 2, "compared": 2, "same": 2, "divergent": 0,
                                            "incomplete": 0, "first_divergence": None, "truncated": False})
        self.assertEqual([e["name"] for e in self.fed()], ["start", "x", "start", "x"])
        # The second step starts from the state the first step produced.
        self.assertEqual([c["snapshot"].get("step") for c in self.calls()], [None, 1, None, 1])

    def test_first_divergence_names_the_step_and_the_field(self):
        cli, paths = self.fake({"a": [self.SEND, [{"kind": "save"}]],
                               "b": [[dict(self.SEND[0], idle_term=6)], [{"kind": "journal", "code": "other"}]]})
        path = self.history([{"id": "start", "event": {"kind": "input", "name": "start"}}, self.answer()],
                            pin(paths["a"]), pin(paths["b"]))
        proc = self.run_tool(paths["a"], paths["b"], "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        report = json.loads(proc.stdout)
        first = report["summary"]["first_divergence"]
        self.assertEqual((first["step"], first["fields"]), (0, ["planned_orders"]))
        self.assertEqual((first["planned_orders"]["old"][0]["idle_term"], first["planned_orders"]["new"][0]["idle_term"]), (5, 6))
        self.assertEqual(report["steps"][1]["fields"], ["planned_orders"])
        self.assertEqual(report["summary"]["divergent"], 2)
        self.assertEqual(report["parties"], {"old": ["agent"], "new": ["agent"]})
        self.assertEqual([e["orders"] for e in report["effects"]["new"]][1][0]["code"], "other")

    def test_response_is_not_fed_when_the_replay_sent_something_else(self):
        cli, paths = self.fake({"a": [self.SEND, [{"kind": "save"}]],
                               "b": [[dict(self.SEND[0], party="reviewer", input="changed")], [{"kind": "save"}]]})
        path = self.history([{"event": {"kind": "input", "name": "start"}}, self.answer(),
                             {"event": {"kind": "input", "name": "third"}}],
                            pin(paths["a"]), pin(paths["b"]))
        proc = self.run_tool(paths["a"], paths["b"], "--history", path, "--cli", cli)
        # The changed send is a divergence at step 0; at step 1 the old response has no evidence on the new side.
        self.assertEqual(proc.returncode, 1, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual([s["status"] for s in report["steps"]], ["divergent", "incomplete", "incomplete"])
        self.assertEqual(report["summary"]["first_divergence"]["fields"], ["planned_orders"])
        self.assertEqual((report["steps"][1]["old"], report["steps"][1]["new"]), ("replayed", "send_changed"))
        self.assertEqual(report["steps"][2]["new"], "not_reached")
        self.assertEqual([e["name"] for e in self.fed()], ["start", "x", "third", "start"])

    def test_response_to_a_step_that_sent_nothing_is_incomplete(self):
        cli, paths = self.fake({"a": [[{"kind": "save"}]]})
        path = self.history([{"event": {"kind": "input", "name": "start"}}, self.answer(kind="expired")],
                            pin(paths["a"]), pin(paths["a"]))
        proc = self.run_tool(paths["a"], paths["a"], "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["steps"][1]["old"], "send_not_open")
        self.assertEqual([e["name"] for e in self.fed()], ["start", "start"])

    def test_two_sends_in_one_step_are_ambiguous(self):
        two = [self.SEND[0], dict(self.SEND[0], input="again")]
        cli, paths = self.fake({"a": [two, [{"kind": "save"}]]})
        path = self.history([{"event": {"kind": "input", "name": "start"}}, self.answer()],
                            pin(paths["a"]), pin(paths["a"]))
        proc = self.run_tool(paths["a"], paths["a"], "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["steps"][1]["old"], "send_ambiguous")
        self.assertEqual([e["name"] for e in self.fed()], ["start", "start"])

    def test_terminal_response_closes_the_request(self):
        # A request answered once is closed: a late expiry of it is not fed either.
        cli, paths = self.fake({"a": [self.SEND, [{"kind": "save"}], [{"kind": "save"}]]})
        path = self.history([{"event": {"kind": "input", "name": "start"}}, self.answer(), self.answer(kind="expired")],
                            pin(paths["a"]), pin(paths["a"]))
        proc = self.run_tool(paths["a"], paths["a"], "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["steps"][2]["old"], "send_not_open")
        self.assertEqual([e["kind"] for e in self.fed()], ["input", "answered", "input", "answered"])

    def test_progress_keeps_the_request_open(self):
        cli, paths = self.fake({"a": [self.SEND, [{"kind": "save"}], [{"kind": "save"}], [{"kind": "save"}]]})
        path = self.history([{"event": {"kind": "input", "name": "start"}},
                             self.answer(kind="progress"), self.answer(), self.answer(kind="expired")],
                            pin(paths["a"]), pin(paths["a"]))
        proc = self.run_tool(paths["a"], paths["a"], "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual([s["status"] for s in json.loads(proc.stdout)["steps"]],
                         ["same", "same", "same", "incomplete"])
        self.assertEqual([e["kind"] for e in self.fed()], ["input", "progress", "answered", "input", "progress", "answered"])

    def test_cancelled_send_cannot_be_answered(self):
        cli, paths = self.fake({"a": [self.SEND, [{"kind": "cancel", "party": "agent"}], [{"kind": "save"}]]})
        path = self.history([{"event": {"kind": "input", "name": "start"}},
                             {"event": {"kind": "input", "name": "cancel"}}, self.answer()],
                            pin(paths["a"]), pin(paths["a"]))
        proc = self.run_tool(paths["a"], paths["a"], "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["steps"][2]["old"], "send_not_open")

    def test_truncated_history_is_incomplete(self):
        cli, paths = self.fake({"a": [[{"kind": "save"}]]})
        path = self.history([{"event": {"kind": "input", "name": "start"}}], pin(paths["a"]), pin(paths["a"]),
                            recorded_steps=3)
        proc = self.run_tool(paths["a"], paths["a"], "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        summary = json.loads(proc.stdout)["summary"]
        self.assertEqual((summary["same"], summary["incomplete"], summary["truncated"]), (1, 2, True))
        path = self.history([{"event": {"kind": "input", "name": "start"}}], pin(paths["a"]), pin(paths["a"]),
                            recorded_steps=0)
        self.assertEqual(self.run_tool(paths["a"], paths["a"], "--history", path, "--cli", cli).returncode, 2)

    def test_refusals(self):
        cli, paths = self.fake({"a": [[{"kind": "save"}]]})
        machine = paths["a"]
        start = {"event": {"kind": "input", "name": "start"}}
        other_id = self.answer(request="agent-2")
        cases = {
            "no_binding": [{"event": {"kind": "answered", "name": "answer", "request": "agent-1"}}],
            "other_request": [start, {"event": {"kind": "answered", "name": "a", "request": "r-2"},
                                      "response_to": dict(self.BINDING, request="agent-1")}],
            "binding_to_own_step": [self.answer()],
            "second_id_for_one_send": [start, self.answer(), other_id],
            "binding_without_party": [start, {"event": {"kind": "answered", "name": "a", "request": "r"},
                                              "response_to": {"request": "r", "send": 0, "input": "q"}}],
            "input_event_with_binding": [dict(start, response_to=self.BINDING)],
            "unknown_kind": [{"event": {"kind": "signal", "name": "x"}}],
            "empty": [],
        }
        for name, events in cases.items():
            with self.subTest(name):
                path = self.history(events, pin(machine), pin(machine))
                proc = self.run_tool(machine, machine, "--history", path, "--cli", cli)
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertEqual(proc.stdout, "")
        self.assertFalse(self.log.exists())
        # The refusal does not repeat the request IDs or payloads of the history.
        path = self.history(cases["other_request"], pin(machine), pin(machine))
        proc = self.run_tool(machine, machine, "--history", path, "--cli", cli)
        self.assertNotIn("r-2", proc.stderr)
        self.assertNotIn("agent-1", proc.stderr)

    def test_pin_and_document_refusals(self):
        cli, paths = self.fake({"a": [[{"kind": "save"}]]})
        machine = paths["a"]
        events = [{"event": {"kind": "input", "name": "start"}}]
        stale = pin(machine)
        machine.write_text("# Machine changed\n")
        proc = self.run_tool(machine, machine, "--history", self.history(events, stale, stale), "--cli", cli)
        self.assertEqual((proc.returncode, "sha256" in proc.stderr), (2, True))

        current = pin(machine)
        machine.write_text("# Machine\n")
        # The positional sources are what is checked; the path written in the history is only a label.
        proc = self.run_tool(machine, machine, "--history", self.history(events, current, current), "--cli", cli)
        self.assertEqual(proc.returncode, 2)
        proc = self.run_tool(self.work / "missing.md", machine, "--history",
                             self.history(events, current, current), "--cli", cli)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

        for document in ({"format": "alula-compare-history", "version": 2, "versions": {}},
                         {"format": "other", "version": 1}, [1, 2]):
            path = self.work / "h.json"
            path.write_text(json.dumps(document))
            proc = self.run_tool(machine, machine, "--history", path, "--cli", cli)
            self.assertEqual(proc.returncode, 2, document)
        path = self.work / "h.json"
        path.write_text("{not json")
        self.assertEqual(self.run_tool(machine, machine, "--history", path, "--cli", cli).returncode, 2)
        self.assertEqual(self.run_tool(machine, machine, "--cli", cli).returncode, 2)
        self.assertEqual(self.run_tool(machine, machine, "--history", self.work / "missing.json", "--cli", cli).returncode, 2)

    def test_registry_pin_and_override(self):
        cli, paths = self.fake({"a": [[{"kind": "save"}]]})
        machine = paths["a"]
        events = [{"event": {"kind": "input", "name": "start"}}]
        registry = self.work / "registry.md"
        registry.write_text("registry one\n")
        sides = dict(registry={"path": "registry.md", "sha256": sha(registry)})
        path = self.history(events, pin(machine, **sides), pin(machine, **sides))
        registry.write_text("registry two\n")
        proc = self.run_tool(machine, machine, "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("registry", proc.stderr)

        # An override cannot bypass the pin: the same content under another name is accepted, a changed one refused.
        same = self.work / "same-registry.md"
        same.write_text("registry one\n")
        proc = self.run_tool(machine, machine, "--history", path, "--cli", cli, "--registry", same)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        calls = self.calls()
        self.assertEqual([c["args"][c["args"].index("--registry") + 1] for c in calls], [str(same)] * 2)
        proc = self.run_tool(machine, machine, "--history", path, "--cli", cli, "--registry", registry)
        self.assertEqual(proc.returncode, 2)
        # Without a pinned registry the override is used and its digest is reported.
        path = self.history(events, pin(machine), pin(machine))
        proc = self.run_tool(machine, machine, "--history", path, "--cli", cli, "--registry", registry)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["versions"]["new"]["registry"]["sha256"], sha(registry))
        self.assertEqual(self.run_tool(machine, machine, "--history", path, "--cli", cli,
                                       "--registry", self.work / "none.md").returncode, 2)

    def test_payloads_are_digested_unless_values_is_given(self):
        orders = [[dict(self.SEND[0], input=SECRET)],
                  [{"kind": "journal", "code": "got_reply", "params": [{"name": "text", "value": SECRET}]}]]
        cli, paths = self.fake({"a": orders, "b": orders})
        path = self.history([{"event": {"kind": "input", "name": "start"}},
                             self.answer(binding=dict(self.BINDING, input=SECRET), input=SECRET)],
                            pin(paths["a"]), pin(paths["b"]))
        proc = self.run_tool(paths["a"], paths["b"], "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn(SECRET, proc.stdout + proc.stderr)
        self.assertIn("sha256:", proc.stdout)
        report = json.loads(proc.stdout)
        self.assertEqual((report["values"], report["effects"]["old"][0]["orders"][0]["party"]), ("digested", "agent"))
        self.assertEqual(report["effects"]["old"][1]["orders"][0]["code"], "got_reply")
        proc = self.run_tool(paths["a"], paths["b"], "--history", path, "--cli", cli, "--values")
        self.assertEqual(json.loads(proc.stdout)["values"], "plain")
        self.assertIn(SECRET, proc.stdout)

    def test_inspect_failure_is_incomplete_not_divergence(self):
        cli, paths = self.fake({"a": [[{"kind": "save"}]]})
        broken = self.work / "broken.sh"
        broken.write_text("#!/bin/sh\necho bad >&2\nexit 1\n")
        broken.chmod(0o755)
        path = self.history([{"event": {"kind": "input", "name": "start"}}], pin(paths["a"]), pin(paths["a"]))
        proc = self.run_tool(paths["a"], paths["a"], "--history", path, "--cli", broken)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["steps"][0]["old"], "inspect_exit_1")

    # ---- real inspect ----
    def real_cli(self):
        for candidate in (os.environ.get("ALULA_CLI"), ROOT / "target" / "alula"):
            if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
                return Path(candidate).resolve()
        return None

    def variant(self, name, *replacements):
        text = MACHINE.read_text()
        for old, new in replacements:
            self.assertIn(old, text)
            text = text.replace(old, new)
        path = self.work / name
        path.write_text(text)
        return path

    def real_history(self, events, old, new):
        host = {"registry": {"path": str(REGISTRY), "sha256": sha(REGISTRY)},
                "journal": {"path": str(JOURNAL), "sha256": sha(JOURNAL)}}
        for source in (old, new):
            self.work.joinpath(source.name).write_bytes(source.read_bytes())
        self_path = self.work / "real-history.json"
        self_path.write_text(json.dumps({
            "format": "alula-compare-history", "version": 1, "initial": INITIAL,
            "versions": {"old": pin(old, **host), "new": pin(new, **host)}, "events": events}))
        return self.work / old.name, self.work / new.name, self_path

    REAL_EVENTS = lambda self: [
        {"id": "start", "event": {"kind": "input", "name": "start", "id": "input-1", "step": 1, "at": 1000}},
        {"id": "answer", "event": {"kind": "answered", "name": "answer", "request": "agent-1", "input": SECRET,
                                   "step": 2, "at": 1100},
         "response_to": {"request": "agent-1", "send": 0, "party": "agent", "input": "the question"}},
        {"id": "note", "event": {"kind": "input", "name": "note", "input": json.dumps({"content": "look"}), "step": 3}},
        {"id": "accept", "event": {"kind": "input", "name": "accept", "step": 4}},
    ]

    def test_real_same_machine_is_identical(self):
        cli = self.real_cli()
        if cli is None:
            self.skipTest("no alula CLI: set ALULA_CLI or build target/alula")
        old, new, path = self.real_history(self.REAL_EVENTS(), MACHINE, MACHINE)
        proc = self.run_tool(old, new, "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        report = json.loads(proc.stdout)
        self.assertEqual(report["summary"]["divergent"], 0)
        self.assertEqual(report["summary"]["same"], 4)
        self.assertEqual(report["machine"], {"old": "Retry", "new": "Retry"})
        self.assertEqual([o["kind"] for o in report["effects"]["old"][3]["orders"]], ["journal", "finish", "save"])
        self.assertEqual(report["parties"], {"old": ["agent"], "new": ["agent"]})
        self.assertNotIn(SECRET, proc.stdout)
        # Nothing was written beside the history.
        self.assertEqual(sorted(p.name for p in self.work.iterdir()),
                         sorted(["real-history.json", old.name]))

    def test_real_changed_send_does_not_receive_the_old_response(self):
        cli = self.real_cli()
        if cli is None:
            self.skipTest("no alula CLI")
        new = self.variant("retry-ask.md", ("the question", "the other question"))
        old, new, path = self.real_history(self.REAL_EVENTS(), MACHINE, new)
        proc = self.run_tool(old, new, "--history", path, "--cli", cli)
        # The changed request is the first divergence; the recorded answer is then evidence-less on the new side.
        self.assertEqual(proc.returncode, 1, proc.stderr + proc.stdout)
        report = json.loads(proc.stdout)
        self.assertEqual([s["status"] for s in report["steps"]], ["divergent", "incomplete", "incomplete", "incomplete"])
        self.assertEqual(report["summary"]["first_divergence"]["fields"], ["planned_orders"])
        self.assertEqual(report["steps"][1]["new"], "send_changed")
        # The old version went on to the end on its own evidence; the new one was not fed the answer.
        self.assertEqual(len(report["effects"]["old"]), 4)
        self.assertEqual(len(report["effects"]["new"]), 1)

    def test_real_mutations_show_first_divergence(self):
        cli = self.real_cli()
        if cli is None:
            self.skipTest("no alula CLI")
        cases = {
            "intent": (("Idle term: 5000", "Idle term: 6000"), 0, ["planned_orders"]),
            "state": (("| notes | int>=0 | 0 | yes |", "| notes | int>=0 | 1 | yes |"), 0, ["after"]),
            "effect": (('journal("accepted")', 'journal("review_again")'), 3, ["planned_orders"]),
        }
        for name, (replacement, step, fields) in cases.items():
            with self.subTest(name):
                new = self.variant(f"retry-{name}.alula.md", replacement)
                old, new, path = self.real_history(self.REAL_EVENTS(), MACHINE, new)
                proc = self.run_tool(old, new, "--history", path, "--cli", cli)
                self.assertEqual(proc.returncode, 1, proc.stderr + proc.stdout)
                first = json.loads(proc.stdout)["summary"]["first_divergence"]
                self.assertEqual((first["step"], first["fields"]), (step, fields))

    def test_real_stale_pin_is_refused(self):
        cli = self.real_cli()
        if cli is None:
            self.skipTest("no alula CLI")
        old, new, path = self.real_history(self.REAL_EVENTS(), MACHINE, MACHINE)
        new.write_text(new.read_text() + "\n")
        proc = self.run_tool(old, new, "--history", path, "--cli", cli)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("sha256", proc.stderr)
        self.assertEqual(proc.stdout, "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
