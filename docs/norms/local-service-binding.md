# Explicit local binding for a service party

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

The [example](../../probes/local-service/README.md) exercises the binding
against a fixture. External authorization, protected storage, crash recovery,
timing enforcement and side-effect idempotency remain responsibilities of the
embedding host and provider.
