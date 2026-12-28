"""Offline CLI and diagnostics tests for the OpenAPI importer."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


PROBE = Path(__file__).resolve().parent
GENERATOR = PROBE.parents[1] / "tools" / "openapi037.py"
FIXTURE = PROBE / "gitlab.json"
PIPELINE = "/api/v4/projects/{id}/pipelines/{pipeline_id}"
ISSUE = "/api/v4/projects/{project}/issues"


def reversed_objects(value):
    if isinstance(value, dict):
        return {key: reversed_objects(item) for key, item in reversed(value.items())}
    if isinstance(value, list):
        return [reversed_objects(item) for item in value]
    return value


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.input = self.root / "gitlab.json"
        self.output = self.root / "generated.nv"
        (self.root / "models.json").write_bytes((PROBE / "models.json").read_bytes())
        self.document = json.loads(FIXTURE.read_bytes())

    def invoke(self, *args, pin=True):
        self.input.write_text(json.dumps(self.document), encoding="utf-8")
        options = ["--dependency", "models.json"] if pin else []
        return subprocess.run(
            [sys.executable, GENERATOR, self.input, "-o", self.output, *options, *args],
            text=True, capture_output=True, check=False,
        )

    def succeeds(self, *args):
        process = self.invoke(*args)
        self.assertEqual(process.returncode, 0, process.stderr)
        return self.output.read_bytes()

    def rejects(self, where, reason, *args, pin=True):
        process = self.invoke(*args, pin=pin)
        self.assertEqual(process.returncode, 1, process.stderr)
        self.assertFalse(self.output.exists())
        self.assertIn(where, process.stderr)
        self.assertIn(reason, process.stderr)
        self.assertNotIn("Traceback", process.stderr)

    def test_determinism_and_no_authority_import(self):
        first = self.succeeds()
        self.document = reversed_objects(self.document)
        self.assertEqual(first, self.succeeds())
        self.assertNotIn(b"must-not-be-emitted", first)
        self.assertNotIn(b"never-import-this-token", first)
        self.assertIn(b'route_id: "pipelineStatus"', first)

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML is optional")
    def test_yaml_document(self):
        source = self.root / "health.yaml"
        source.write_text("""openapi: 3.1.1
info: {title: Health, version: "1"}
paths:
  /health:
    get:
      operationId: health
      responses:
        "204": {description: OK}
""", encoding="utf-8")
        process = subprocess.run(
            [sys.executable, GENERATOR, source, "-o", self.output],
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn(b"export fn build_health", self.output.read_bytes())

    def test_generation_failure_preserves_existing_output(self):
        previous = self.succeeds()
        self.document["openapi"] = "3.0.0"
        self.assertEqual(self.invoke().returncode, 1)
        self.assertEqual(self.output.read_bytes(), previous)

    def test_missing_operation_id_requires_selection(self):
        del self.document["paths"][PIPELINE]["get"]["operationId"]
        self.rejects("/get/operationId", "select with --operation")
        result = self.succeeds("--operation", "GET", PIPELINE, "readPipeline")
        self.assertIn(b'route_id: "readPipeline"', result)
        self.assertNotIn(b"build_create_issue", result)

    def test_ambiguous_operation_id_requires_selection(self):
        self.document["paths"][ISSUE]["post"]["operationId"] = "pipelineStatus"
        self.rejects("/get/operationId", "ambiguous operationId")
        result = self.succeeds("--operation", "POST", ISSUE, "writeIssue")
        self.assertIn(b"build_write_issue", result)

    def test_colliding_nova_names(self):
        self.document["paths"][ISSUE]["post"]["operationId"] = "pipeline_status"
        self.rejects("/post", "collides")

    def test_unpinned_reference_rejected_even_when_present(self):
        self.rejects("/schema/$ref", "not in the pinned bundle", pin=False)

    def test_external_uri_is_rejected(self):
        self.document["paths"][PIPELINE]["get"]["responses"]["200"]["content"]["application/json"]["schema"] = {
            "$ref": "https://example.invalid/models.json"
        }
        self.rejects("/schema/$ref", "pinned local bundle")

    def test_cyclic_schema(self):
        self.document["components"]["schemas"]["NewIssue"]["properties"]["parent"] = {
            "$ref": "#/components/schemas/NewIssue"
        }
        self.rejects("gitlab.json#/components/schemas/NewIssue", "recursive schemas")

    def test_unsupported_keyword_has_document_pointer(self):
        self.document["components"]["schemas"]["NewIssue"]["properties"]["title"]["pattern"] = ".*"
        self.rejects("gitlab.json#/components/schemas/NewIssue/properties/title/pattern", "unsupported field")

    def test_unsupported_parameter_serialization(self):
        self.document["paths"][PIPELINE]["get"]["parameters"][2]["explode"] = False
        self.rejects("/get/parameters/2/schema", "exploded scalar query array")

    def test_duplicate_parameter(self):
        params = self.document["paths"][PIPELINE]["get"]["parameters"]
        params.append(params[0].copy())
        self.rejects("/get/parameters/4", "duplicate parameter")

    def test_path_parameter_override(self):
        self.document["paths"][PIPELINE]["get"]["parameters"].append({
            "name": "id", "in": "path", "required": True, "schema": {"type": "string"},
        })
        self.assertIn(b"path_id str", self.succeeds())

    def test_missing_path_parameter(self):
        del self.document["paths"][PIPELINE]["parameters"]
        self.rejects("gitlab.json#/paths/~1api", "no declared parameter")

    def test_executor_controlled_header(self):
        self.document["paths"][PIPELINE]["get"]["parameters"][3]["name"] = "aUtHoRiZaTiOn"
        self.rejects("/parameters/3/name", "executor-controlled header")

    def test_unsupported_media_type(self):
        content = self.document["paths"][ISSUE]["post"]["requestBody"]["content"]
        content["text/plain"] = content.pop("application/json")
        self.rejects("/requestBody/content/text~1plain", "unsupported field")


if __name__ == "__main__":
    unittest.main()
