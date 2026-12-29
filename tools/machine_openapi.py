"""Project checked Alula compile JSON onto OpenAPI 3.1 components.schemas.

The start event uses machine/value.nv's Value codec and machine_run/chain.nv's
input checks. Successful end values use the same codec, with top-level Text
printed verbatim by the executor. The result schema describes the payload.
"""

from copy import deepcopy
import re
import unicodedata


_MIN_INT = -(2**63)
_MAX_INT = 2**63 - 1
_ID = r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$"
_FAIL_CODES = (
    "NoResult", "ModelRefused", "ConnectionLost", "FormNotFixed", "Timeout",
    "Cancelled", "StoppedByHuman", "CeilingReached", "MaxTokens", "MaxTurnRequests",
)
_TEXT_TYPES = {"str", "id", "set"}
_NULL = {"type": "null"}


def _word_start(char):
    return char == "_" or char.isalpha()


def _word_char(char):
    return _word_start(char) or char in "0123456789" or unicodedata.category(char) in {"Mn", "Mc"}


class _TypeParser:
    """Read the type grammar emitted by compile (syntax/types.nv)."""

    def __init__(self, source, legacy):
        self.source = source
        self.legacy = legacy
        self.at = 0

    def fail(self, message):
        raise ValueError(f"{message} at offset {self.at} in {self.source!r}")

    def peek(self):
        while self.at < len(self.source) and self.source[self.at] in " \t\r\n":
            self.at += 1
        return self.source[self.at:self.at + 1]

    def eat(self, token):
        self.peek()
        if self.source.startswith(token, self.at):
            self.at += len(token)
            return True
        return False

    def expect(self, token):
        if not self.eat(token):
            self.fail(f"expected {token!r}")

    def quoted(self):
        self.expect('"')
        out = []
        escapes = {'"': '"', "\\": "\\", "n": "\n", "r": "\r", "t": "\t", "$": "$", "0": "\0"}
        while self.at < len(self.source):
            char = self.source[self.at]
            self.at += 1
            if char == '"':
                return "".join(out)
            if char in "\r\n":
                break
            if char == "\\":
                escaped = self.source[self.at:self.at + 1]
                self.at += 1
                if escaped == "u":
                    match = re.match(r"\{([0-9a-fA-F]{1,6})\}", self.source[self.at:])
                    if not match:
                        self.fail("invalid Unicode escape")
                    code = int(match[1], 16)
                    if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
                        self.fail("invalid Unicode scalar")
                    out.append(chr(code))
                    self.at += len(match[0])
                elif escaped in escapes:
                    out.append(escapes[escaped])
                else:
                    self.fail("unknown quoted-word escape")
            else:
                out.append(char)
        self.fail("unclosed quoted word")

    def mapping(self, kind):
        self.expect("{")
        key = self.type()
        self.expect(":")
        value = self.type()
        self.expect("}")
        return kind, key, value

    def type(self):
        first = self.peek()
        if first == '"':
            words = [self.quoted()]
            while self.eat("|"):
                words.append(self.quoted())
            if len(words) < 2:
                self.fail("a literal set requires at least two words")
            return "set", tuple(dict.fromkeys(words))
        for token, kind in (("?", "optional"), ("[]", "list")):
            if self.eat(token):
                if self.peek() == '"':
                    self.fail("expected parentheses around literal set")
                return kind, self.type()
        if first == "{":
            return self.mapping("map")
        if self.eat("("):
            items = [self.type()]
            while self.eat(","):
                items.append(self.type())
            self.expect(")")
            if len(items) == 1:
                if items[0][0] != "set":
                    self.fail("a tuple requires at least two items")
                return items[0]
            return "tuple", tuple(items)
        if not _word_start(first):
            self.fail("expected a type")
        start = self.at
        self.at += 1
        while self.at < len(self.source) and _word_char(self.source[self.at]):
            self.at += 1
        name = self.source[start:self.at]
        if name == "full":
            return self.mapping("full")
        if name == "DecodeOutcome":
            self.expect("(")
            inner = self.type()
            self.expect(")")
            return "decode", inner
        if name == "int" and self.eat(">="):
            self.peek()
            match = re.match(r"-?[0-9](?:_?[0-9])*", self.source[self.at:])
            if not match:
                self.fail("expected an integer bound")
            self.at += len(match[0])
            bound = int(match[0])
            if not _MIN_INT <= bound <= _MAX_INT:
                self.fail("integer bound outside int64")
            return "int", bound
        if name in {"text", "float"}:
            if not self.legacy:
                self.fail("expected str or f64")
            name = {"text": "str", "float": "f64"}[name]
        if name in {"str", "int", "f64", "bool", "nothing", "id"}:
            return (name,)
        return "named", name


def _object(properties, required=None, *, extra=False):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": extra,
    }


def _tuple(items):
    return {"type": "array", "prefixItems": items, "minItems": len(items), "items": False}


def _union(choices, *, exclusive=False):
    if len(choices) == 1:
        return choices[0]
    return {"oneOf" if exclusive else "anyOf": choices}


def _literal(value):
    return {"const": value}


def _variant(name, case, fields=None, *, allow_empty_fields=False):
    properties = {"$variant": _literal(name), "name": _literal(case)}
    required = list(properties)
    if fields is not None:
        properties["fields"] = fields
        if not allow_empty_fields:
            required.append("fields")
    return _object(properties, required)


def _keys_once(pairs, keys):
    pairs["maxItems"] = len(keys)
    pairs["allOf"] = [
        {"contains": {"prefixItems": [key]}, "minContains": 0, "maxContains": 1}
        for key in keys
    ]


def _identifier(name):
    # The OpenAPI Components Object restricts keys to [a-zA-Z0-9._-].
    if re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        return name
    return "Type." + name.encode("utf-8").hex()


class _Projection:
    def __init__(self, tree):
        version = tree.get("alula_version", "0.38")
        if version not in ("0.32", "0.33", "0.34", "0.35", "0.36", "0.37", "0.38"):
            raise ValueError(f"unsupported Alula version {version!r}")
        self.legacy = version == "0.32"
        self.states = [state["name"] for state in tree.get("states", [])]
        definitions = tree.get("types", {})
        self.records = {item["name"]: item["fields"] for item in definitions.get("records", [])}
        self.records["JournalEvent"] = [
            {"name": "code", "type": "str"}, {"name": "params", "type": "[](str, str)"},
        ]
        self.variants = {item["name"]: item["cases"] for item in definitions.get("variants", [])}
        self.variants["FailCode"] = [{"name": name} for name in _FAIL_CODES]
        self.variants["Signal"] = [{"name": name} for name in ("Stop", "Continue", "Halt", "Cancel")]
        self.components = {"Input": {}, "Result": {}}
        self.names = {}

    def parse(self, source, path):
        if not isinstance(source, str):
            raise ValueError(f"{path}: expected an Alula type string")
        parser = _TypeParser(source, self.legacy)
        try:
            spec = parser.type()
            if parser.peek():
                parser.fail("unexpected text")
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
        return spec

    def fields(self, fields, path, *, result, start=False):
        properties = {}
        required = []
        for field in fields:
            name = field["name"]
            field_path = f"{path}.{name}"
            if name in properties:
                raise ValueError(f"{field_path}: duplicate field")
            if set(field) - {"name", "type"}:
                raise ValueError(f"{field_path}: unsupported field metadata")
            spec = self.parse(field["type"], field_path)
            schema = self.schema(spec, field_path, result=result)
            if start and spec[0] == "optional":
                schema = {**schema, "default": None}
            else:
                required.append(name)
            properties[name] = schema
        # The start reader fetches declared names and ignores all other keys.
        return _object(properties, required, extra=start)

    def named(self, name, path, *, result):
        key = (name, result)
        if key in self.names:
            return {"$ref": f"#/components/schemas/{self.names[key]}"}
        base = _identifier(name)
        component = base
        if component in self.components:
            component = ("Result." if result else "Input.") + base
        self.names[key] = component
        self.components[component] = {}
        if name == "State":
            schema = self.state_schema()
        elif name in self.records:
            fields = self.fields(self.records[name], name, result=result)
            schema = _object({"$record": _literal(name), "fields": fields})
        elif name in self.variants:
            choices = []
            for case in self.variants[name]:
                case_name = case["name"]
                fields = case.get("fields", [])
                field_schema = None
                if fields or not result:
                    field_schema = self.fields(fields, f"{name}.{case_name}", result=result)
                choices.append(_variant(name, case_name, field_schema, allow_empty_fields=not fields))
            if not choices:
                raise ValueError(f"{path}: variant {name!r} has no cases")
            schema = _union(choices, exclusive=True)
        else:
            raise ValueError(f"{path}: unknown Alula type {name!r}")
        self.components[component] = schema
        return {"$ref": f"#/components/schemas/{component}"}

    def state_schema(self):
        schema = {"type": "string"}
        if len(self.states) >= 2:
            schema["enum"] = self.states
        return schema

    def text_schema(self, spec):
        kind = spec[0]
        if kind == "str":
            return {"type": "string"}
        if kind == "id":
            return {"type": "string", "pattern": _ID, "minLength": 36, "maxLength": 36}
        if kind == "set":
            return {"type": "string", "enum": list(spec[1])}
        if spec == ("named", "State"):
            return self.state_schema()
        return None

    def mapping(self, spec, path, *, result):
        kind, key, value = spec
        key_schema = self.schema(key, f"{path} key", result=result)
        value_schema = self.schema(value, f"{path} value", result=result)
        pairs = {
            "type": "array",
            "items": _tuple([key_schema, value_schema]),
            "uniqueItems": True,
        }
        text_key = self.text_schema(key)
        if kind == "full":
            if key[0] != "named" or key[1] not in self.variants:
                raise ValueError(f"{path}: a full map requires an enum key")
            cases = self.variants[key[1]]
            if any(case.get("fields") for case in cases):
                raise ValueError(f"{path}: a full map requires a fieldless enum key")
            pairs.update(minItems=len(cases), maxItems=len(cases))
            pairs["allOf"] = [
                {"contains": {"prefixItems": [{"properties": {"name": _literal(case["name"])}}]}}
                for case in cases
            ]
            return _object({"$dict": pairs})
        if key == ("bool",):
            _keys_once(pairs, [_literal(False), _literal(True)])
        elif text_key is not None and "enum" in text_key:
            _keys_once(pairs, [_literal(word) for word in text_key["enum"]])
        elif key[0] == "named" and key[1] in self.variants and all(
            not case.get("fields") for case in self.variants[key[1]]
        ):
            _keys_once(pairs, [
                {"properties": {"name": _literal(case["name"])}}
                for case in self.variants[key[1]]
            ])
        elif key == ("nothing",):
            pairs["maxItems"] = 1
        else:
            pairs["description"] = "Alula requires distinct decoded dictionary keys."
        plain = {"type": "object", "maxProperties": 0}
        if text_key is not None:
            plain = {
                "type": "object",
                "propertyNames": {**text_key, "not": {"pattern": r"^\$"}},
                "additionalProperties": value_schema,
            }
            if result:
                if "enum" in text_key:
                    if not any(word.startswith("$") for word in text_key["enum"]):
                        return plain
                elif key == ("id",):
                    return plain
                pairs["contains"] = {"prefixItems": [{"pattern": r"^\$"}]}
        if result:
            pairs["minItems"] = 1
        return _union([plain, _object({"$dict": pairs})])

    def schema(self, spec, path, *, result):
        kind = spec[0]
        if spec != ("named", "State"):
            text = self.text_schema(spec)
            if text is not None:
                return text
        if kind == "named":
            return self.named(spec[1], path, result=result)
        if kind == "int":
            return {
                "type": "integer", "format": "int64",
                "minimum": spec[1] if len(spec) == 2 else _MIN_INT, "maximum": _MAX_INT,
                "description": "Use a JSON number without a decimal point or exponent.",
            }
        if kind == "f64":
            return _union([
                {"type": "number", "format": "double",
                 "description": "Use a JSON number with a decimal point or exponent."},
                _object({"$float": {"enum": ["NaN", "Infinity", "-Infinity"]}}),
            ], exclusive=True)
        if kind == "bool":
            return {"type": "boolean"}
        if kind == "nothing":
            return dict(_NULL)
        if kind == "optional":
            inner = self.schema(spec[1], path, result=result)
            # Bare values are accepted on input and can be returned by end expressions.
            choices = [dict(_NULL), _object({"$some": inner})]
            if spec[1][0] != "nothing":
                choices.append(inner)
            return _union(choices)
        if kind == "list":
            return {"type": "array", "items": self.schema(spec[1], f"{path}[]", result=result)}
        if kind == "tuple":
            items = [self.schema(item, f"{path}[{i}]", result=result) for i, item in enumerate(spec[1])]
            return _object({"$tuple": _tuple(items)})
        if kind in {"map", "full"}:
            return self.mapping(spec, path, result=result)
        if kind == "decode":
            inner = self.schema(spec[1], f"{path}.value", result=result)
            return _union([
                _variant("DecodeOutcome", "Accepted", _object({"value": inner}, extra=not result)),
                _variant("DecodeOutcome", "Rejected", _object({
                    "path": {"type": "string"}, "reason": {"type": "string"},
                })),
            ], exclusive=True)
        raise ValueError(f"{path}: unsupported Alula type {kind!r}")


def schemas(tree: dict) -> dict:
    """Return Input, Result, and reachable definitions for components.schemas.

    Refs are local to the OpenAPI document. When a named type occurs on both
    sides, a separate result component describes the emitted form. An omitted
    optional input field defaults to null. Input invariants still run in Alula.
    Result projects the declared type. The executor serializes the end
    expression directly, so this projection assumes the expression honors it.

    JSON Schema validates parsed values, so number spelling, duplicate JSON
    member names, the runtime depth limit, and general dictionary-key equality
    are checked by Alula. Invalid or unsupported declarations raise ValueError.
    """
    if not isinstance(tree, dict) or tree.get("kind") != "machine":
        raise ValueError("expected a checked Alula machine compile JSON object")
    try:
        projection = _Projection(tree)
        if "input" in tree:
            start = tree["input"]
            if set(start) - {"fields", "invariants"}:
                raise ValueError("$.input: unsupported input metadata")
            projection.components["Input"] = projection.fields(start["fields"], "$.input", result=False, start=True)
            if start.get("invariants"):
                projection.components["Input"]["x-alula-invariants"] = deepcopy(start["invariants"])
        else:
            projection.components["Input"] = {"description": "Alula ignores the input when the machine has no input declaration."}

        result = projection.parse(tree["ends"]["result"], "$.ends.result")
        inner = result
        while inner[0] == "optional":
            inner = inner[1]
        if inner != result and (inner[0] in _TEXT_TYPES or inner == ("named", "State")):
            raise ValueError("$.ends.result: top-level optional text is ambiguous in the CLI reply")
        projection.components["Result"] = projection.schema(result, "$.ends.result", result=True)
        return projection.components
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError(f"invalid checked machine compile JSON: {exc}") from exc
