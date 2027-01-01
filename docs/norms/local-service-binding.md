# Explicit local binding for a service party

## Choosing the request shape

Follow [section 4.2 of the language specification](../../spec/alula-spec.en.md#42-appeal).
Pass a typed value directly when it already represents the complete request.
Declare the contract once in the host registry. For example, the foreground
Process binding with named grants in Alula 0.40 takes this registry input type

```alula
ProcessRequest enum
  | RunIt { grant str, program str, argv []str, folder str, stdin str }
```

The machine imports the input, result and their dependencies through the
service ID. Use the local party name at the call site.

```markdown
- Party: shell
- Request: ProcessRequest.RunIt { grant: "log", program: input.program, argv: ["thread", "log", input.reviewer, "--all", "--json"], folder: input.folder, stdin: "" }
```

See the [machine](../../probes/pilot040/thread-log.alula.md) and its
[registry](../../probes/pilot040/process-registry.md). The operator still pins
the program and exact arguments. Use a field table when assembling a record
field by field. Existing services keep their declared input types.

## Local binding bundle

Candidate for Alula 0.35.0. A machine declares the existing `service` party and
uses the existing registry contract. The machine compiler freezes the same
input and result types for all providers. Machine, registry and HTTP bundle
formats keep their existing versions.

A host can select a local binding in a version 1 binding bundle. The binding
has exactly these keys.

| Key | Meaning |
|---|---|
| `service_id` | Service contract slot in the registry |
| `provider_kind` | The explicit value `local` |
| `handler` | Exact ID registered by the embedding host |
| `implementation_digest` | Pinned `sha256:` digest of the handler |
| `total_ms` | Positive total time budget in milliseconds |

The host authorizes the binding and matches the handler ID and digest. A
missing, duplicate or mismatching handler fails before provider invocation.
The host validates every required local binding at startup. There is no search
for HTTP or another handler after refusal. HTTP bindings use their existing
validation and resolver. Local bindings do not have endpoints, mapping
callbacks, headers or secrets.

The embedding host supplies the frozen input/result schemas and declarations
to `prepare_local_call`. Alula validates the input with the canonical codec
and computes the existing service admission fingerprint and stable effect
key. The provider receives typed input and the stable key, with no engine or
store authority handle. Host code must resolve handlers from the same
registry it authorized. Returned evidence includes the contract-encoded
response and typed bytes. An invalid response requires reconciliation or an
explicit host decision.

Before I/O the host durably admits the call and acquires one exclusive
`Dispatching` claim using the existing service-call ledger. A matching receipt
is checked by `dispatch_local`. The host controls the receipt provenance,
ownership, freshness, invocation uniqueness and enforcement of the deadline.
It may dispatch only once per authorized claim. Persist the call, original
typed input, pinned binding and outcome so a restarted worker can reconstruct
the same identity. An error, lost answer or `LocalUnknown` may mean the effect
already ran. Recovery calls `reconcile_local` for a matching unknown call.
The provider lookup is read-only and returns evidence or retains unknown.
The host commits evidence and applies the existing explicit resolution and
acknowledgement protocol. This module does not implement a second ledger or
promise exactly-once execution.

## From a machine request to the service input

`prepare_local_call` takes the service contract's [typed JSON](../../spec/alula-value-codec.md).
The host passes a frozen contract and a matching service ID. A raw
`PartyRequest[str].input` can use a different representation. There is currently
no public function that projects an arbitrary party request to this contract.

The [interpreter](../../src/machine_run/chain.nv) writes an empty body for no
fields, a single text value verbatim, and otherwise an internal `Request` record.
In the example, `BranchInput` has two string fields. The validated `fields`
object happens to match the service input. With a single required string field,
use the exact text as that field's value, including empty text and JSON-looking
text. A single non-text value still uses the internal wrapper. Nested records
and variants carry internal type tags. The integration codec expects record
objects and variants with `case` and `fields`, even for a case with no fields.
It encodes an i64 as a decimal string.

A proposed adapter, tentatively called `service_input`, should use the checked
service party, its input type, field names, nominal type identities and
reachable declarations. Validate the value recursively before producing
typed JSON and canonical bytes. If the representation is ambiguous, stop
before admission and I/O. Do not infer the representation by trying multiple decoders. A future
adapter could take the typed value before the interpreter turns it into text.
This recommendation adds no API and leaves the HTTP body unchanged.

For cross-runtime tests compare the canonical bytes and rejection cases on
the same frozen schema, including a restart. Cover empty and JSON-looking text,
nested records, variants with and without fields, an i64 above the JavaScript
safe integer range, reordered fields, extra or missing fields and a mismatched
nominal type. A runtime lacking a service profile must report it as unsupported.

The [example](../../probes/local-service/README.md) exercises the binding
against a fixture. External authorization, protected storage, crash recovery,
timing enforcement and side-effect idempotency remain responsibilities of the
embedding host and provider.
