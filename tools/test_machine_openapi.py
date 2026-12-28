"""Schema assertions and an optional checked-compile/executor round trip."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from machine_openapi import schemas

try:
    from jsonschema import Draft202012Validator
except ImportError:
    Draft202012Validator = None


def field(name, type_text):
    return {"name": name, "type": type_text}


def tree(*fields, result="nothing", records=(), variants=()):
    return {
        "kind": "machine",
        "alula_version": "0.37",
        "input": {"fields": list(fields)},
        "types": {"records": list(records), "variants": list(variants)},
        "states": [{"name": "Start"}, {"name": "Done"}],
        "ends": {"result": result},
    }


CHOICE = {
    "name": "Choice",
    "cases": [{"name": "Empty"}, {"name": "Item", "fields": [field("packet", "Packet")]}],
}
PACKET = {"name": "Packet", "fields": [field("value", "?int>=-1_000")]}
SWITCH = {
    "name": "Switch",
    "cases": [{"name": "On"}, {"name": "Off"}],
    "values": [["On", "active"], ["Off", "inactive"]],
}


def variant(case, type_name="Choice", **fields):
    value = {"$variant": type_name, "name": case}
    if fields:
        value["fields"] = fields
    return value


class ShapeTests(unittest.TestCase):
    def test_components_and_default(self):
        machine = tree(
            field("choice", "Choice"), field("amount", "?int"),
            result="Choice", records=[PACKET, {"name": "Unused", "fields": []}], variants=[CHOICE],
        )
        result = schemas(machine)
        self.assertEqual(list(result), ["Input", "Result", "Choice", "Packet", "Result.Choice", "Result.Packet"])
        self.assertEqual(result["Input"]["required"], ["choice"])
        self.assertIsNone(result["Input"]["properties"]["amount"]["default"])
        self.assertNotIn("default", result["Packet"]["properties"]["fields"]["properties"]["value"])
        self.assertEqual(result["Input"]["properties"]["choice"], {"$ref": "#/components/schemas/Choice"})
        self.assertEqual(result["Result"], {"$ref": "#/components/schemas/Result.Choice"})
        self.assertEqual(json.dumps(result), json.dumps(schemas(json.loads(json.dumps(machine, sort_keys=True)))))

    def test_no_input_and_invariants(self):
        machine = tree(result="str")
        del machine["input"]
        self.assertNotIn("type", schemas(machine)["Input"])
        self.assertEqual(schemas(machine)["Result"], {"type": "string"})

        machine = tree(field("n", "int"))
        machine["input"]["invariants"] = [{"op": "lit", "value": True}]
        components = schemas(machine)
        self.assertEqual(components["Input"]["x-alula-invariants"], machine["input"]["invariants"])
        components["Input"]["x-alula-invariants"][0]["value"] = False
        self.assertTrue(machine["input"]["invariants"][0]["value"])

    def test_recursive_names_and_reserved_component_keys(self):
        record = {"name": "Input", "fields": [field("next", "?Input"), field("тег", "Слово")]}
        other = {"name": "Слово", "fields": []}
        components = schemas(tree(field("root", "Input"), result="Input", records=[record, other]))
        self.assertEqual(components["Input"]["properties"]["root"], {"$ref": "#/components/schemas/Input.Input"})
        self.assertEqual(components["Result"], {"$ref": "#/components/schemas/Result.Input"})
        for name in components:
            self.assertRegex(name, r"^[A-Za-z0-9._-]+$")

    def test_literal_set_grammar(self):
        result = schemas(tree(result=r'"a | b" | "x\u{1f642}" | "line\n\0\$" | "q\""'))
        self.assertEqual(result["Result"]["enum"], ["a | b", "x🙂", "line\n\0$", 'q"'])

    def test_legacy_type_words(self):
        machine = tree(field("name", "text"), result="float")
        machine["alula_version"] = "0.32"
        self.assertEqual(schemas(machine)["Input"]["properties"]["name"], {"type": "string"})
        machine["alula_version"] = "0.37"
        with self.assertRaisesRegex(ValueError, "str or f64"):
            schemas(machine)

    def test_unsupported_shapes(self):
        for result, message in (
            ("?str", "optional text"), ('??("a" | "b")', "optional text"),
            ("?State", "optional text"), ("?id", "optional text"),
            ("Missing", "unknown Alula type"), ("(int)", "tuple"),
            ("int>=9223372036854775808", "outside int64"),
            ("full {str: int}", "requires an enum"),
            ("[]int trailing", "unexpected text"),
        ):
            with self.subTest(result=result), self.assertRaisesRegex(ValueError, message):
                schemas(tree(result=result))

        invalid_field = {**field("n", "int"), "default": 1}
        with self.assertRaisesRegex(ValueError, "unsupported field metadata"):
            schemas(tree(invalid_field))
        with self.assertRaisesRegex(ValueError, "checked Alula machine"):
            schemas({"kind": "library"})


@unittest.skipIf(Draft202012Validator is None, "optional jsonschema package is unavailable")
class ValidationTests(unittest.TestCase):
    def check_values(self, components, name, accepted, rejected):
        validator = Draft202012Validator({
            **components[name], "components": {"schemas": components},
        })
        for schema in components.values():
            validator.check_schema(schema)
        for value in accepted:
            with self.subTest(accepted=value):
                self.assertTrue(validator.is_valid(value), list(validator.iter_errors(value)))
        for value in rejected:
            with self.subTest(rejected=value):
                self.assertFalse(validator.is_valid(value))

    def test_nested_cli_tags(self):
        components = schemas(tree(
            field("choice", "Choice"), field("maybe", "??(bool, []int)"),
            result="Choice", records=[PACKET], variants=[CHOICE],
        ))
        packet = {"$record": "Packet", "fields": {"value": None}}
        self.check_values(
            components,
            "Input",
            [
                {"choice": variant("Empty")},
                {"choice": {**variant("Empty"), "fields": {}}, "ignored": {"$bad": True}},
                {"choice": variant("Item", packet=packet), "maybe": {"$tuple": [True, [1, 2]]}},
                {"choice": variant("Empty"), "maybe": {"$some": None}},
            ],
            [
                [], {}, {"choice": "Empty"}, {"choice": variant("Other")},
                {"choice": variant("Item", packet={"$record": "Packet", "fields": {}})},
                {"choice": variant("Item", packet={"value": None})},
                {"choice": variant("Empty", unexpected=3)},
                {"choice": variant("Empty"), "maybe": [True, [1, 2]]},
                {"choice": variant("Empty"), "maybe": {"$tuple": [True]}},
                {"choice": variant("Empty"), "maybe": {"$tuple": [True, [0], 0]}},
            ],
        )
        self.check_values(
            components, "Result", [variant("Empty"), variant("Item", packet=packet)],
            [{**variant("Empty"), "fields": {}}, {"case": "Empty", "fields": {}}],
        )

    def test_scalars_lists_and_builtins(self):
        components = schemas(tree(
            field("n", "int>=-1"), field("points", "[]f64"), field("id", "id"),
            field("state", "State"), field("code", "FailCode"),
            field("signal", "?Signal"),
        ))
        valid = {
            "n": -1, "points": [1.5, {"$float": "NaN"}], "id": "01234567-0000-abcd-0000-000000000000",
            "state": "Done", "code": variant("Timeout", "FailCode"),
            "signal": {"$some": variant("Stop", "Signal")},
        }
        self.check_values(components, "Input", [valid], [
            {**valid, "n": -2}, {**valid, "n": 2**63}, {**valid, "n": True},
            {**valid, "points": ["NaN"]}, {**valid, "points": [{"$float": "NAN"}]},
            {**valid, "id": valid["id"].upper()}, {**valid, "id": valid["id"] + "\n"},
            {**valid, "state": "Unknown"}, {**valid, "code": "timeout"}, {**valid, "signal": "stop"},
        ])

    def test_dictionary_forms(self):
        text = schemas(tree(field("dict", "{str: int}"), result="{str: int}"))
        self.check_values(text, "Input", [
            {"dict": {}}, {"dict": {"a": 3}}, {"dict": {"$dict": [["a", 3], ["$key", 4]]}},
        ], [
            {"dict": [["a", 3]]}, {"dict": {"$key": 4}}, {"dict": {"$dict": [[1, 3]]}},
            {"dict": {"$dict": [["a", 3]], "a": 3}},
        ])
        self.check_values(text, "Result", [
            {"a": 3}, {"$dict": [["a", 3], ["$key", 4]]},
        ], [{"$dict": [["a", 3]]}, {"$dict": []}])

        boolean = schemas(tree(field("dict", "{bool: int}")))
        self.check_values(boolean, "Input", [
            {"dict": {}}, {"dict": {"$dict": [[True, 1], [False, 2]]}},
        ], [{"dict": {"true": 1}}, {"dict": {"$dict": [[True, 1], [True, 2]]}}])

        full = schemas(tree(result="full {Switch: ?str}", variants=[SWITCH]))
        on, off = variant("On", "Switch"), variant("Off", "Switch")
        self.check_values(full, "Result", [{"$dict": [[on, None], [off, {"$some": "ok"}]]}], [
            {}, {"$dict": [[on, None]]}, {"$dict": [[on, None], [on, "again"]]},
            {"$dict": [["active", None], ["inactive", "ok"]]},
        ])


_CLI = Path(os.environ.get(
    "ALULA_TEST_CLI", Path(__file__).resolve().parents[1] / "target" / "alula"
)).resolve()

_SOURCE = """# Machine: Probe

- machine: Probe
- revision: 1
- alula_version: 0.37
- language: en

## Types

```alula
Packet { value ?int }
Choice enum
  | Empty
  | Item { packet Packet }
```

## Input

| name | type | note |
|---|---|---|
| choice | Choice | — |
| amount | ?int | — |

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| choice | Choice | input.choice | — |

## States

- Initial state: Done

### Done — end

## Output

- Result: Choice

| end | when | response |
|---|---|---|
| Done | true | Response(choice) |
"""


@unittest.skipUnless(_CLI.is_file(), "set ALULA_TEST_CLI to run against the Alula CLI")
class CliTests(unittest.TestCase):
    def test_checked_compile_and_start(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "probe.alula.md").write_text(_SOURCE, encoding="utf-8")
            (work / "registry.md").touch()
            (work / "executor.toml").touch()
            compiled = subprocess.run(
                [_CLI, "compile", "probe.alula.md"], cwd=work, check=True, capture_output=True, text=True,
            )
            components = schemas(json.loads(compiled.stdout))
            (work / "input.json").write_text(json.dumps({
                "choice": variant("Item", packet={"$record": "Packet", "fields": {"value": 2}}),
                "ignored": {"$bogus": True},
            }), encoding="utf-8")
            args = [_CLI, "start", "probe.alula.md", "--registry", "registry.md",
                    "--config", "executor.toml", "--input", "input.json"]
            started = subprocess.run(args, cwd=work, check=True, capture_output=True, text=True)
            result = json.loads(started.stdout.split("\n", 2)[2])
            self.assertEqual(result, variant("Item", packet={
                "$record": "Packet", "fields": {"value": {"$some": 2}},
            }))
            if Draft202012Validator is not None:
                for name, value in (("Input", json.loads((work / "input.json").read_text(encoding="utf-8"))), ("Result", result)):
                    Draft202012Validator({
                        **components[name], "components": {"schemas": components},
                    }).validate(value)

            (work / "input.json").write_text('{"choice":{"case":"Empty","fields":{}}}', encoding="utf-8")
            rejected = subprocess.run(args, cwd=work, capture_output=True, text=True)
            self.assertEqual(rejected.returncode, 1, rejected)
            self.assertIn("input rejected", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
