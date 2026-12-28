# OpenAPI 3.1 client probe

Generate a pure Nova client from committed inputs using Python 3.10 or later.
JSON uses the standard library. YAML uses a locally installed PyYAML.

```sh
python3 tools/openapi037.py probes/openapi037/gitlab.json \
  --dependency models.json --module alula.openapi_client -o /tmp/client.nv
```

All operations are selected by default and must have distinct, usable
`operationId` values. To select a subset or assign stable IDs when names are missing
or ambiguous, repeat `--operation METHOD PATH ROUTE_ID`. A dependency path is relative
to the entry document's directory. Keep the entry document and all dependency bytes
under version control. The importer resolves only explicitly listed files, including
nested references, and supports JSON Pointer fragments. It never follows remote URLs.
Diagnostics identify the file and JSON Pointer. A generation failure leaves an
existing output file untouched.

## Nova interface

Put the generated source in the module named by `--module`. For an operation
such as `pipelineStatus`, the module exports:

- `build_pipeline_status(PipelineStatusRequest) -> Result[HttpPlan, str]`
- `decode_pipeline_status(WireResponse) -> Result[PipelineStatusResponse, str]`

A builder without parameters or a body takes `()`. Request parameters have
`path_`, `query_`, or `header_` field prefixes. JSON record fields have a
`field_` prefix. Wire names retain their spelling. Optional fields use
`Option[T]`. An optional nullable field uses `Option[Option[T]]` so omission
and an explicit JSON null remain distinguishable. Status cases use names such
as `Status200`, `Status4XX`, and `Default`.

The builder produces the SDK's `HttpPlan`. Dynamic path values and query pairs
are raw data for the executor to encode. The integrator links the route ID to
a trusted binding with the selected method, endpoint, and permissions.
The builder sets `Content-Type: application/json` when a JSON body is present. The generator ignores OpenAPI `servers` and `security`.
An adapter maps its machine request to the generated request and maps the
decoded wire result back to its machine result. Request-specific checks,
such as confirming that returned identifiers match the requested project and
pipeline, belong in that adapter.

## Supported document subset

- Explicit scalar schemas for strings, booleans, signed 64-bit JSON integers,
  and finite Nova `f64` numbers. Supported formats are `int32`, `int64`, and
  `double`. Scalar enums and constants are checked during encoding and decoding.
  Integer values must use integer tokens on the wire. The SDK JSON number
  accessor requires integer tokens used as numbers to be exactly representable
  as `f64`.
- Arrays with an item schema, records with declared properties and required
  fields, and two-type unions with null. Closed records reject unknown keys.
  Open records accept and discard unknown keys during decoding. Supported
  constraints include numeric bounds, string lengths measured in Unicode
  scalars, and array lengths.
- Required whole-segment path parameters, simple scalar headers, form scalar
  query parameters, and exploded form arrays of scalar query values.
  Operation-level parameters override matching path-item parameters.
- JSON request bodies and JSON or empty response bodies. Exact status codes
  take precedence over status ranges and then `default`. The decoder checks
  the received status and body using the SDK's `WireResponse`.

Other schema keywords and serializations produce diagnostics when reachable
from a selected operation. This includes recursive schemas, polymorphic
combinators, schemas for additional properties, cookie parameters, multipart
bodies, and response header decoding.

## Offline verification

```sh
source ~/.bb-scratch/alula-0.35.2/env.sh
export PATH="$HOME/.local/bin:$PATH"
probes/openapi037/proof.sh
```

While developing in separate checkouts, pass the local Alula checkout
containing `src/service_adapters` as the first argument. The proof script
uses a temporary package with the actual SDK sources and no remote
dependencies. It checks generator diagnostics, compares two clean generations,
and compiles with strict effects using `nova-heavy-slot --targeted`. The probe
compares a generated path and decoder with the SDK’s handwritten GitLab adapter,
exercises JSON body and response failures, and verifies that a wire type change
breaks the unchanged adapter at compilation.
