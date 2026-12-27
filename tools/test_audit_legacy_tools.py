"""Regression cases for the read-only migration inventory."""
import runpy
from pathlib import Path
import unittest

audit = runpy.run_path(str(Path(__file__).with_name("audit-legacy-tools.py")))["audit"]


class InventoryTest(unittest.TestCase):
    def test_explicit_bindings_and_nested_uses(self):
        tree = dict(kind="machine", alula_version="0.35",
                    primitives=[dict(name=n) for n in ("run_command", "lookup", "sha256")],
                    definitions=[dict(name="read_file", body=dict(op="call", fn="sha256"))],
                    states=[dict(actions=[
                        dict(do="if", then=[dict(do="call", primitive="run_command")]),
                        dict(do="assign", value=dict(op="call", fn="lookup")),
                        dict(do="assign", value=dict(op="call", fn="read_file")),
                        dict(do="assign", value=dict(op="lit", value=dict(op="call", fn="lookup"))),
                    ])])
        result = list(audit(tree, {"run_command": "run_command", "lookup": "file_exists",
                                   "read_file": "read_file", "sha256": "sha256"}))
        self.assertEqual([(v["pointer"], v["operation"]) for v in result], [
            ("/definitions/0/body", "sha256"),
            ("/states/0/actions/0/then/0", "RunIt"),
            ("/states/0/actions/1/value", "exists"),
        ])
        self.assertEqual(list(audit(tree, {})), [])

    def test_version_gate(self):
        with self.assertRaises(ValueError):
            list(audit(dict(kind="machine", alula_version="0.34"), {}))


if __name__ == "__main__":
    unittest.main()
