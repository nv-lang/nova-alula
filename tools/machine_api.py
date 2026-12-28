"""Generate a pinned Nova entry point and OpenAPI 3.1 document for a checked Alula machine."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from machine_openapi import schemas


def entry(source, registry, text_result):
    return '''module alula.published_api

import std.net.{Net, real_net}
import std.fs.{Path, read}
import std.os.{args, Os}
import alula.machine_gateway.{serve}
import alula.standard_executor.{PublishedMachine, machine_request}

fn handle(method str, key str, body str) Fs Os Io Time -> (int, str) {
    ro spec = PublishedMachine {
        source_hash: "%s",
        registry_hash: "%s",
        text_result: %s
    }
    ro action = if method == "GET" { "get" } else if body == "" { "resume" } else { "create" }
    machine_request(spec, action, key, body)
}

fn main() Fs Os Io Time -> () {
    ro a = args().collect()
    if a.len() != 3 { panic("expected PORT TOKEN_FILE") }
    ro secret = read(Path.posix(a[2])).unwrap().to_str().unwrap()
    with Net = real_net() {
        match serve(a[1].to_int().unwrap(), secret, handle) {
            Ok(_) => ()
            Err(reason) => panic(reason)
        }
    }
}
''' % (source, registry, str(text_result).lower())


def representation(schema):
    return {"application/json": {"schema": schema}}


def envelope(states, result=False):
    fields = {"status": {"type": "string", "enum": states}}
    if result:
        fields["result"] = {"$ref": "#/components/schemas/Result"}
    return {"type": "object", "required": list(fields), "properties": fields, "additionalProperties": False}


def operation(name):
    create = name == "create"
    spec = {"operationId": name, "parameters": [{
        "name": "Idempotency-Key" if create else "key", "in": "header" if create else "path",
        "required": True, "schema": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,64}$"}
    }]}
    if create:
        spec["requestBody"] = {"required": True, "content": representation({"$ref": "#/components/schemas/Input"})}
        spec["description"] = "One key binds one exact input byte sequence. A replay reads the last saved outcome."
    elif name == "get":
        spec["description"] = "Read the last saved observation without advancing the machine."
    else:
        spec["description"] = "Advance or reconcile the original instance without repeating uncertain effects."
    spec["responses"] = {
        str(code): {"description": desc, "content": representation(shape)}
        for code, desc, shape in [
            (200, "Completed", envelope(["finished"], True)),
            (202, "Awaiting progress or evidence", envelope(["pending", "unknown"])),
            (422, "Machine refusal", envelope(["refused"])),
            (409, "Conflicting input, changed deployment or active owner", envelope(["error"])),
            ("default", "Request or host error", envelope(["error"])),
        ]
    }
    return spec


def generate(cli, machine, registry, out):
    src, reg = machine.read_bytes(), registry.read_bytes()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root / "machine.alula.md").write_bytes(src)
        (root / "registry.md").write_bytes(reg)
        tree = json.loads(subprocess.check_output(
            [cli.resolve(), "compile", "machine.alula.md", "--registry", "registry.md"], cwd=root))
    components = schemas(tree)
    if "input" not in tree:
        components["Input"] = {"type": "object"}
    pins = [hashlib.sha256(data).hexdigest() for data in (src, reg)]
    doc = {"openapi": "3.1.0", "info": {"title": tree["machine"], "version": str(tree["revision"])},
           "x-alula": {"machine_sha256": pins[0], "registry_sha256": pins[1], "language": tree["alula_version"]},
           "paths": {"/v1/instances": {"post": operation("create")},
                     "/v1/instances/{key}": {"get": operation("get")},
                     "/v1/instances/{key}/resume": {"post": operation("resume")}},
           "components": {"schemas": components, "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}},
           "security": [{"bearer": []}]}
    result = components["Result"]
    if "$ref" in result:
        result = components[result["$ref"].split("/")[-1]]
    code = entry(*pins, result.get("type") == "string")
    encoded = json.dumps(doc, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    out.mkdir(parents=True, exist_ok=False)
    (out / "main.nv").write_bytes(code.encode())
    (out / "openapi.json").write_bytes(encoded.encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("alula", "machine", "registry", "out"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    try:
        generate(args.alula, args.machine, args.registry, args.out)
    except (OSError, ValueError, subprocess.CalledProcessError) as err:
        parser.error(str(err))
