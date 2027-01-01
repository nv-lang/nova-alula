#!/usr/bin/env python3
"""Compile a pinned OpenAPI 3.1 document into an effect-free Nova HTTP client."""

import argparse
from collections import Counter
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import posixpath
import re
import tempfile
from urllib.parse import unquote, urlsplit


class Diagnostic(ValueError):
    pass


def pointer(value):
    return str(value).replace("~", "~0").replace("/", "~1")


@dataclass(frozen=True)
class Node:
    file: str
    path: str
    value: object

    def fail(self, message):
        raise Diagnostic(f"{self.file}#{self.path}: {message}")

    def child(self, key, default=None):
        value = self.value[key] if isinstance(self.value, list) else self.obj().get(key, default)
        return Node(self.file, f"{self.path}/{pointer(key)}", value)

    def obj(self):
        if not isinstance(self.value, dict):
            self.fail("expected an object")
        return self.value

    def array(self):
        if not isinstance(self.value, list):
            self.fail("expected an array")
        return [self.child(index) for index in range(len(self.value))]

    def string(self):
        if not isinstance(self.value, str) or not self.value:
            self.fail("expected a nonempty string")
        return self.value

    def flag(self, key, default=False):
        child = self.child(key, default)
        if type(child.value) is not bool:
            child.fail("expected a boolean")
        return child.value

    def keys(self, *allowed, extensions=False):
        for key in sorted(self.obj()):
            if key not in allowed and not (extensions and key.startswith("x-")):
                self.child(key).fail("unsupported field")


def pairs(items):
    result = {}
    for key, value in items:
        if not isinstance(key, str):
            raise ValueError(f"expected a string key, got {key!r}")
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def nonfinite(value):
    raise ValueError(f"invalid JSON number {value}")


def load(path):
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() not in (".yaml", ".yml"):
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite)
    try:
        import yaml
    except ImportError as error:
        raise ValueError("YAML input requires locally installed PyYAML") from error

    class Loader(yaml.SafeLoader):
        # OpenAPI YAML uses JSON values and string mapping keys.
        yaml_implicit_resolvers = {
            key: [(tag, pattern) for tag, pattern in rules
                  if tag.rsplit(":", 1)[-1] in ("null", "int", "float")]
            for key, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
        }

        def construct_mapping(self, node, deep=False):
            return pairs(self.construct_pairs(node, deep=deep))

    Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(true|false)$"), list("tf"))
    return yaml.load(raw, Loader=Loader)


class Bundle:
    def __init__(self, source, dependencies):
        source = source.resolve()
        root = source.parent
        self.entry = source.name
        self.documents = {}
        for file in [source, *(root / dependency for dependency in dependencies)]:
            try:
                resolved = file.resolve()
                name = resolved.relative_to(root).as_posix()
                self.documents[name] = load(resolved)
            except (OSError, ValueError, UnicodeError) as error:
                raise Diagnostic(f"{file.name}#: {error}") from error
            except Exception as error:
                if type(error).__module__.startswith("yaml."):
                    raise Diagnostic(f"{file.name}#: {error}") from error
                raise

    def deref(self, node, schema=False):
        seen = set()
        while "$ref" in node.obj():
            if (node.file, node.path) in seen:
                node.fail("cyclic reference")
            seen.add((node.file, node.path))
            siblings = ("title", "description", "summary", "$comment", "deprecated", "examples", "default") if schema else ("summary", "description")
            node.keys("$ref", *siblings)
            ref = node.child("$ref")
            target = ref.string()
            try:
                uri = urlsplit(target)
            except ValueError:
                ref.fail("invalid reference URI")
            if uri.scheme or uri.netloc or uri.query or uri.path.startswith("/"):
                ref.fail("reference must point into the pinned local bundle")
            file = (posixpath.normpath(posixpath.join(posixpath.dirname(node.file), unquote(uri.path)))
                    if uri.path else node.file)
            if file not in self.documents:
                ref.fail(f"reference file {file!r} is not in the pinned bundle")
            fragment = unquote(uri.fragment)
            node = Node(file, "", self.documents[file])
            if not fragment:
                continue
            if not fragment.startswith("/"):
                ref.fail("only JSON Pointer fragments are supported")
            for part in fragment[1:].split("/"):
                if schema and isinstance(node.value, dict):
                    for keyword in ("$id", "$schema"):
                        if isinstance(node.value.get(keyword), str):
                            node.child(keyword).fail("unsupported reference target scope")
                if re.search(r"~(?![01])", part):
                    ref.fail("invalid JSON Pointer escape")
                key = part.replace("~1", "/").replace("~0", "~")
                if isinstance(node.value, list) and re.fullmatch(r"0|[1-9][0-9]*", key) and len(key) < 20:
                    index = int(key)
                    if index < len(node.value):
                        node = node.child(index)
                        continue
                if not isinstance(node.value, dict) or key not in node.value:
                    ref.fail(f"unresolved JSON Pointer {fragment!r}")
                node = node.child(key)
        return node


METHODS = frozenset("get put post delete options head patch trace".split())
SCALARS = {"string": ("str", "str"), "boolean": ("bool", "bool"),
           "integer": ("int", "int"), "number": ("f64", "num")}
ANNOTATIONS = ("title", "description", "$comment", "deprecated", "examples", "example", "default")
INT_MIN, INT_MAX = -(2**63), 2**63 - 1
TOKEN = r"[!#$%&'*+.^_`|~0-9A-Za-z-]+"
FORBIDDEN_HEADERS = frozenset("""
accept authorization connection content-length content-type cookie expect host keep-alive
proxy-authenticate proxy-authorization proxy-connection te trailer transfer-encoding upgrade
""".split())


def snake(value):
    value = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", value)
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value)
    return re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()


def pascal(value):
    return "".join(part.capitalize() for part in snake(value).split("_"))


def unique(seen, name, node):
    if name in seen:
        node.fail(f"generated identifier {name!r} collides with {seen[name]}")
    seen[name] = f"{node.file}#{node.path}"
    return name


def literal(value):
    if isinstance(value, str):
        result = []
        escapes = {'"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t"}
        for char in value:
            if 0xD800 <= ord(char) <= 0xDFFF:
                raise Diagnostic("wire strings must contain Unicode scalar values")
            result.append(escapes.get(char, f"\\u{{{ord(char):x}}}" if ord(char) < 32 or ord(char) == 127 else char))
        return '"' + "".join(result).replace("${", "\\${") + '"'
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value == INT_MIN and type(value) is int:
        return "int.MIN"
    return repr(value)


@dataclass
class Schema:
    name: str
    kind: str
    typ: str
    nullable: bool = False
    item: "Schema | None" = None

    @property
    def codec(self):
        return snake(self.name)


class Generator:
    def __init__(self, bundle):
        self.bundle = bundle
        self.active = set()
        self.schemas = {}
        self.names = {}
        self.code = []

    def schema(self, node, name):
        node = self.bundle.deref(node, schema=True)
        key = (node.file, node.path)
        if key in self.active:
            node.fail("recursive schemas are unsupported")
        if key in self.schemas:
            return self.schemas[key]
        if node.path.startswith("/components/schemas/") and node.path.count("/") == 3:
            name = "Schema" + pascal(node.path.split("/")[-1].replace("~1", "/").replace("~0", "~"))
        unique(self.names, name, node)
        self.active.add(key)
        obj = node.obj()
        kind = obj.get("type")
        nullable = isinstance(kind, list)
        if nullable:
            if len(kind) != 2 or kind.count("null") != 1 or not all(isinstance(t, str) for t in kind):
                node.child("type").fail("only a two-type union with null is supported")
            kind = next(t for t in kind if t != "null")
        if not isinstance(kind, str) or kind not in (*SCALARS, "array", "object"):
            node.child("type").fail("expected a supported explicit schema type")
        item = None
        if nullable and ("enum" in obj or "const" in obj):
            node.fail("enum and const on nullable schemas are unsupported")
        if kind in SCALARS:
            typ, encode, decode = self.scalar(node, kind)
        elif kind == "array":
            item = self.schema(node.child("items"), name + "Item")
            typ, encode, decode = self.array(node, item)
        else:
            typ, encode, decode = self.record(node, name)
        schema = Schema(name, kind, f"Option[{typ}]" if nullable else typ, nullable, item)
        if nullable:
            self.emit_codec("nonnull_" + schema.codec, typ, encode, decode)
            encode = [
                "match value {",
                "    None => Ok(JsonValue.null())",
                f"    Some(inner) => encode_nonnull_{schema.codec}(inner)",
                "}",
            ]
            decode = [
                "if wire.is_null() { return Ok(None) }",
                f"Ok(Some(decode_nonnull_{schema.codec}(wire)?))",
            ]
        self.emit_codec(schema.codec, schema.typ, encode, decode)
        self.active.remove(key)
        self.schemas[key] = schema
        return schema

    def emit_codec(self, name, typ, encode, decode):
        for action, arg, source, target, lines in (
            ("encode", "value", typ, "JsonValue", encode),
            ("decode", "wire", "JsonValue", typ, decode),
        ):
            self.function(f"fn {action}_{name}({arg} {source}) -> Result[{target}, str]", lines)

    def function(self, signature, lines):
        self.code.append(signature + " {\n" + "\n".join("    " + line for line in lines) + "\n}")

    @staticmethod
    def check(node, condition, message):
        return f"if {condition} {{ return Err({literal(node.path + ': ' + message)}) }}"

    def bounds(self, node, checks, value, kind):
        result = []
        for keyword, operator in checks.items():
            if keyword not in node.obj():
                continue
            bound = node.child(keyword)
            n = bound.value
            if kind == "number":
                try:
                    valid = type(n) in (float, int) and math.isfinite(n) and float(n) == n
                except OverflowError:
                    valid = False
                if valid:
                    n = float(n)
            else:
                valid = type(n) is int and INT_MIN <= n <= INT_MAX and (kind != "length" or n >= 0)
            if not valid:
                bound.fail("expected a representable numeric bound")
            result.append(self.check(bound, f"{value} {operator} {literal(n)}", "constraint violated"))
        return result

    def scalar(self, node, kind):
        typ, method = SCALARS[kind]
        supported_formats = {"integer": ("int32", "int64"), "number": ("double",)}
        numeric_checks = {"minimum": "<", "maximum": ">", "exclusiveMinimum": "<=", "exclusiveMaximum": ">="}
        string_checks = {"minLength": "<", "maxLength": ">"}
        checks = []
        keys = ["type", "enum", "const", *ANNOTATIONS]
        if kind in supported_formats:
            keys.append("format")
            fmt = node.obj().get("format")
            if "format" in node.obj() and fmt not in supported_formats[kind]:
                node.child("format").fail("unsupported format")
            if fmt == "int32":
                checks.append(self.check(node.child("format"),
                                         "value < -2147483648 || value > 2147483647", "expected int32"))
        if kind in ("integer", "number"):
            keys.extend(numeric_checks)
            checks.extend(self.bounds(node, numeric_checks, "value", kind))
        if kind == "number":
            checks.insert(0, self.check(node, "!value.is_finite()", "expected a finite number"))
        if kind == "string":
            keys.extend(string_checks)
            checks.extend(self.bounds(node, string_checks, "scalar_length(value)", "length"))
        node.keys(*keys)
        for keyword in ("const", "enum"):
            if keyword not in node.obj():
                continue
            constraint = node.child(keyword)
            values = constraint.array() if keyword == "enum" else [constraint]
            if not values:
                constraint.fail("enum must contain a value")
            expected = {"string": str, "boolean": bool, "integer": int, "number": (int, float)}[kind]
            terms = []
            for item in values:
                value = item.value
                if kind == "number" and type(value) in expected:
                    try:
                        if math.isfinite(value) and float(value) == value:
                            value = float(value)
                    except OverflowError:
                        pass
                if (not isinstance(value, expected) or isinstance(value, bool) != (kind == "boolean")
                    or kind == "integer" and not INT_MIN <= value <= INT_MAX
                    or kind == "number" and (type(value) is not float or not math.isfinite(value))):
                    item.fail("expected a representable value of the schema type")
                term = literal(value)
                if term in terms:
                    item.fail("duplicate enum value")
                terms.append(term)
            checks.append(self.check(constraint, " && ".join(f"value != {term}" for term in terms),
                                     f"{keyword} constraint violated"))
        error = literal(f"{node.path}: expected {kind}")
        return (
            typ,
            [*checks, f"Ok(JsonValue.{method}(value))"],
            [f"ro value = wire.{method}().ok_or({error})?", *checks, "Ok(value)"],
        )

    def array(self, node, item):
        node.keys("type", "items", "minItems", "maxItems", *ANNOTATIONS)
        checks = {"minItems": "<", "maxItems": ">"}
        encode = [
            *self.bounds(node, checks, "value.len()", "length"),
            "mut items = []JsonValue.new()",
            f"for item in value {{ items.push(encode_{item.codec}(item)?) }}",
            "Ok(JsonValue.array(items))",
        ]
        decode = [
            f"ro items = wire.array().ok_or({literal(node.path + ': expected array')})?",
            *self.bounds(node, checks, "items.len()", "length"),
            f"mut value = []{item.typ}.new()",
            f"for item in items {{ value.push(decode_{item.codec}(item)?) }}",
            "Ok(value)",
        ]
        return f"[]{item.typ}", encode, decode

    def record(self, node, name):
        node.keys("type", "properties", "required", "additionalProperties", *ANNOTATIONS)
        closed = not node.flag("additionalProperties", True)
        properties = node.child("properties", {})
        fields = {}
        required = set()
        for entry in node.child("required", []).array():
            key = entry.string()
            if key in required or key not in properties.obj():
                entry.fail("required names must be distinct declared properties")
            required.add(key)
        encode = ["mut obj = JsonObject.new()"]
        decode = [f"ro obj = wire.object().ok_or({literal(node.path + ': expected object')})?"]
        members = []
        for key in sorted(properties.obj()):
            prop = properties.child(key)
            field = unique(fields, "field_" + (snake(key) or "value"), prop)
            child = self.schema(prop, name + pascal(field))
            wire = literal(key)
            if key in required:
                members.append(f"    {field} {child.typ},")
                encode.append(f"ro _ = obj.insert({wire}, encode_{child.codec}(value.{field})?)")
                error = literal(prop.path + ": required property missing")
                decode.append(f"ro {field} = decode_{child.codec}(obj.get({wire}).ok_or({error})?)?")
            else:
                members.append(f"    {field} Option[{child.typ}],")
                encode.extend([
                    f"match value.{field} {{",
                    f"    Some(inner) => {{ ro _ = obj.insert({wire}, encode_{child.codec}(inner)?) }}",
                    "    None => {}",
                    "}",
                ])
                decode.extend([
                    f"ro {field} = match obj.get({wire}) {{",
                    f"    Some(inner) => Some(decode_{child.codec}(inner)?)",
                    "    None => None",
                    "}",
                ])
        if closed:
            keys = sorted(properties.obj())
            condition = " && ".join(f"key != {literal(key)}" for key in keys) or "true"
            if keys:
                decode.extend(["for key in obj.keys() {",
                               "    " + self.check(node, condition, "unexpected property"), "}"])
            else:
                decode.append(self.check(node, "!obj.is_empty()", "unexpected property"))
        if not members:
            return "()", ["Ok(JsonValue.object(JsonObject.new()))"], [*decode, "Ok(())"]
        self.code.append(f"export type {name} {{\n" + "\n".join(members) + "\n}")
        encode.append("Ok(JsonValue.object(obj))")
        decode.append(f"Ok({name} {{ " + ", ".join(fields) + " })")
        return name, encode, decode

    def parameters(self, parent):
        result = {}
        for original in parent.child("parameters", []).array():
            node = self.bundle.deref(original)
            node.keys("name", "in", "description", "required", "deprecated", "style", "explode",
                      "allowReserved", "allowEmptyValue", "schema", "example", "examples", extensions=True)
            location = node.child("in").string()
            name = node.child("name").string()
            if location not in ("path", "query", "header"):
                node.child("in").fail("unsupported parameter location")
            key = location, name.lower() if location == "header" else name
            if key in result:
                node.fail("duplicate parameter")
            if location == "header" and (not re.fullmatch(TOKEN, name) or key[1] in FORBIDDEN_HEADERS):
                node.child("name").fail("invalid or executor-controlled header")
            style = "form" if location == "query" else "simple"
            if node.child("style", style).value != style:
                node.child("style").fail(f"only {style!r} style is supported for {location}")
            for flag in ("allowReserved", "allowEmptyValue"):
                if node.flag(flag):
                    node.child(flag).fail("unsupported parameter serialization")
            result[key] = node
        return result

    def media_schema(self, node, name):
        node.keys("application/json")
        media = node.child("application/json")
        media.keys("schema", "example", "examples", extensions=True)
        return self.schema(media.child("schema"), name)

    def operation(self, path, item, method, operation, route):
        operation.keys("operationId", "parameters", "requestBody", "responses", "tags", "summary",
                       "description", "externalDocs", "deprecated", "security", "servers", extensions=True)
        stem = snake(route)
        if not stem or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", route):
            operation.fail("route ID must be an ASCII identifier with optional dots or hyphens")
        name = "Op" + pascal(route) if stem[0].isdigit() else pascal(route)
        request = unique(self.names, name + "Request", operation)
        response = unique(self.names, name + "Response", operation)
        parameters = self.parameters(item) | self.parameters(operation)
        fields = {}
        members = []
        lines = ["mut path = []PathSegment.new()", "mut query = []Parameter.new()",
                 "mut headers = []Parameter.new()"]
        bindings = {}
        for (location, key), node in sorted(parameters.items()):
            wire_name = node.child("name").string()
            required = node.flag("required")
            if location == "path" and not required:
                node.child("required").fail("path parameters must be required")
            field = unique(fields, f"{location}_{snake(key) or 'value'}", node)
            schema = self.schema(node.child("schema"), name + "Param" + pascal(field))
            explode = node.flag("explode", location == "query")
            array = schema.kind == "array"
            scalar = schema.item if array else schema
            if (schema.nullable or scalar.nullable or scalar.kind not in SCALARS
                or array and (location != "query" or not explode)):
                node.child("schema").fail("parameters require a non-null scalar or an exploded scalar query array")
            members.append(f"    {field} {schema.typ if required else f'Option[{schema.typ}]'},")
            if location == "path":
                bindings[key] = field, schema
                continue
            value = f"input.{field}" if required else "parameter"
            expr = f"encode_{schema.codec}({value})?"
            target = "headers" if location == "header" else "query"
            push = f"{target}.push(Parameter {{ name: {literal(wire_name)}, value: text }})"
            if array:
                actions = [f"ro encoded = {expr}",
                           f"ro items = encoded.array().ok_or({literal(node.path + ': expected array')})?",
                           "for item in items {",
                           "    ro text = parameter_text(item)",
                           "    " + push, "}"]
            else:
                actions = [f"ro text = parameter_text({expr})"]
                if location == "header":
                    actions.append(self.check(node, "!valid_header_value(text)", "invalid header value"))
                actions.append(push)
            if required:
                lines.extend(actions)
            else:
                lines.extend([f"match input.{field} {{", "    Some(parameter) => {",
                              *("        " + action for action in actions), "    }", "    None => {}", "}"])
        seen = set()
        parts = [] if path == "/" else path[1:].split("/")
        for segment in parts:
            placeholder = re.fullmatch(r"\{([^{}]+)\}", segment)
            if placeholder:
                key = placeholder[1]
                if key not in bindings:
                    item.fail(f"path placeholder {key!r} has no declared parameter")
                seen.add(key)
                field, schema = bindings[key]
                value = f"parameter_text(encode_{schema.codec}(input.{field})?)"
                lines.append(f"path.push(PathSegment.Segment {{ value: {value} }})")
            elif re.fullmatch(r"[A-Za-z0-9._~-]+", segment) and segment not in (".", ".."):
                lines.append(f"path.push(PathSegment.Literal {{ value: {literal(segment)} }})")
            else:
                item.fail(f"unsupported literal or partial path segment {segment!r}")
        if seen != bindings.keys():
            item.fail("path parameter has no matching placeholder")
        if "requestBody" in operation.obj():
            body = self.bundle.deref(operation.child("requestBody"))
            body.keys("description", "content", "required", extensions=True)
            schema = self.media_schema(body.child("content"), name + "Body")
            if body.flag("required"):
                members.append(f"    body {schema.typ},")
                lines.append(f"ro body = Some(encode_{schema.codec}(input.body)?.to_str())")
            else:
                members.append(f"    body Option[{schema.typ}],")
                lines.extend([
                    "ro body Option[str] = match input.body {",
                    f"    Some(value) => Some(encode_{schema.codec}(value)?.to_str())",
                    "    None => None",
                    "}",
                ])
            lines.append('if body.is_some() { headers.push(Parameter { name: "Content-Type", value: "application/json" }) }')
        else:
            lines.append("ro body Option[str] = None")
        if members:
            self.code.append(f"export type {request} {{\n" + "\n".join(members) + "\n}")
        else:
            request = "()"
        lines.append(f"Ok(HttpPlan {{ route_id: {literal(route)}, path, query, headers, body }})")
        self.code.append(f"// {method.upper()} {literal(path)}")
        self.function(f"export fn build_{stem}({'input' if members else '_input'} {request}) -> Result[HttpPlan, str]", lines)
        self.responses(operation.child("responses"), stem, name, response, method)

    def responses(self, responses, stem, name, response, method):
        variants = []
        lines = [self.check(responses, "wire.status < 100 || wire.status > 599", "invalid HTTP status")]
        fallback = None
        for status in sorted(responses.obj(), key=lambda key: (key == "default", key.endswith("XX"), key)):
            node = self.bundle.deref(responses.child(status))
            node.keys("description", "content", extensions=True)
            if status == "default":
                suffix, condition = "Default", None
            elif re.fullmatch(r"[1-5]XX", status):
                suffix, condition = "Status" + status, f"wire.status / 100 == {status[0]}"
            elif re.fullmatch(r"[1-5][0-9]{2}", status):
                suffix, condition = "Status" + status, f"wire.status == {status}"
            else:
                responses.child(status).fail("expected a status code, status range or default")
            if node.child("content", {}).obj():
                if method == "head" or status in ("204", "205", "304") or status.startswith("1"):
                    node.child("content").fail("response status cannot carry a body")
                schema = self.media_schema(node.child("content"), name + suffix + "Body")
                variants.append(f"    | {suffix} {{ body {schema.typ} }}")
                message = literal(node.path + ": malformed JSON response")
                action = [
                    f"ro json = match Json.parse(wire.body) {{ Ok(value) => value, Err(_) => return Err({message}) }}",
                    f"return Ok({response}.{suffix} {{ body: decode_{schema.codec}(json)? }})",
                ]
            else:
                variants.append(f"    | {suffix}")
                action = [self.check(node, 'wire.body != ""', "expected an empty response"),
                          f"return Ok({response}.{suffix})"]
            if condition:
                lines.extend([f"if {condition} {{", *("    " + line for line in action), "}"])
            else:
                fallback = action
        if not variants:
            responses.fail("expected at least one response")
        lines.extend(fallback or [f"Err({literal(responses.path + ': undocumented HTTP status')})"])
        self.code.append(f"export type {response} enum\n" + "\n".join(variants))
        self.function(f"export fn decode_{stem}(wire WireResponse) -> Result[{response}, str]", lines)

    def generate(self, module, selection):
        entry = Node(self.bundle.entry, "", self.bundle.documents[self.bundle.entry])
        if not re.fullmatch(r"3\.1\.[0-9]+", entry.child("openapi").string()):
            entry.child("openapi").fail("expected OpenAPI 3.1")
        if "jsonSchemaDialect" in entry.obj():
            dialect = entry.child("jsonSchemaDialect")
            if dialect.value not in ("https://spec.openapis.org/oas/3.1/dialect/base",
                                     "https://json-schema.org/draft/2020-12/schema"):
                dialect.fail("unsupported schema dialect")
        paths = entry.child("paths")
        available = {}
        for path in sorted(paths.obj()):
            if path.startswith("x-"):
                continue
            if not path.startswith("/"):
                paths.child(path).fail("expected an absolute path template")
            item = self.bundle.deref(paths.child(path))
            item.keys(*METHODS, "summary", "description", "servers", "parameters", extensions=True)
            for method in sorted(METHODS & item.obj().keys()):
                available[method, path] = item, item.child(method)
        ids = Counter(op.child("operationId").value for _, op in available.values()
                      if isinstance(op.child("operationId").value, str))
        if not available:
            paths.fail("expected at least one operation")
        if not selection:
            for key, (_, op) in available.items():
                route = op.child("operationId")
                if not isinstance(route.value, str) or not route.value or ids[route.value] != 1:
                    route.fail("missing or ambiguous operationId; select with --operation METHOD PATH ROUTE_ID")
                selection[key] = route.value
        routes = {}
        for (method, path), route in sorted(selection.items(), key=lambda pair: (pair[0][1], pair[0][0])):
            if (method, path) not in available:
                paths.child(path).child(method).fail("selected operation does not exist")
            item, operation = available[method, path]
            unique(routes, snake(route), operation)
            self.operation(path, item, method, operation, route)
        return HEADER.format(module=module) + "\n\n".join(self.code) + "\n"


HEADER = """// Generated by tools/openapi037.py. Do not edit.
module {module}

import std.encoding.json.{{Json, JsonObject, JsonValue}}
import alula.service_adapters.{{HttpPlan, Parameter, PathSegment, WireResponse}}

fn parameter_text(value JsonValue) -> str {{
    match value.str() {{
        Some(text) => text
        None => value.to_str()
    }}
}}

fn valid_header_value(value str) -> bool {{
    for byte in value.bytes() {{
        if byte < 32 || byte == 127 {{ return false }}
    }}
    true
}}

fn scalar_length(value str) -> int {{
    mut count = 0
    for _ in value.chars() {{ count += 1 }}
    count
}}

"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path)
    parser.add_argument("--module", default="openapi_client")
    parser.add_argument("--dependency", action="append", default=[], metavar="FILE",
                        help="allow a pinned file relative to the source directory")
    parser.add_argument("--operation", action="append", nargs=3, default=[], metavar=("METHOD", "PATH", "ROUTE_ID"),
                        help="select an operation and give it a stable route ID")
    args = parser.parse_args()
    try:
        if not re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*", args.module):
            raise Diagnostic("invalid Nova module name")
        selection = {}
        for method, path, route in args.operation:
            key = method.lower(), path
            if key in selection:
                raise Diagnostic(f"duplicate operation selection {method} {path}")
            selection[key] = route
        bundle = Bundle(args.source, args.dependency)
        if args.output.resolve() in {args.source.resolve().parent / name for name in bundle.documents}:
            raise Diagnostic("output would overwrite a pinned input")
        source = Generator(bundle).generate(args.module, selection)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=args.output.parent, delete=False,
        ) as staged:
            temporary = Path(staged.name)
            try:
                staged.write(source)
                staged.flush()
                os.replace(temporary, args.output)
            finally:
                temporary.unlink(missing_ok=True)
    except (Diagnostic, OSError, UnicodeError, RecursionError) as error:
        parser.exit(1, f"openapi037: {error}\n")


if __name__ == "__main__":
    main()
