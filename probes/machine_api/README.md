# GitLabStand machine API proof

Run from the repository root on Linux with Python 3 and the RC3 CLI.

```sh
python3 -B probes/machine_api/proof.py "$PWD/../rc3/alula" --cli-only
python3 -B probes/machine_api/proof.py "$PWD/../rc3/alula" /abs/generated-host
```

Generate the host against [GitLabStand](../service037/gitlab.alula.md) and its
[registry](../service037/registry.md). For Nova builds, source the pinned SDK
environment and run the project's targeted build through the heavy slot.

```sh
source ~/.bb-scratch/alula-0.35.2/env.sh
nova-heavy-slot --targeted <build-command> <args>
```

The proof runs the executable as `generated-host 127.0.0.1 PORT TOKEN_FILE`
with an absolute token-file path. The file contains a raw bearer token without
a newline. The host starts twice with the same private working directory,
including `machine.alula.md`, `registry.md`, `executor.toml`, and the first
process's persisted state. The proof uses SIGKILL between launches.

| Request | Expected behavior |
| --- | --- |
| `POST /v1/instances` with CLI input JSON and `Idempotency-Key` | `200` with `status: finished` and `result: success`, or `202` with `status: unknown` when the outcome is unknown. A byte-identical POST replays saved HTTP state. Different bytes under the same key return `409` before dispatch. |
| `GET /v1/instances/{key}` | Reads cached state. A missing key returns `404`. Repeated GETs are checked against the cached responses and persistent file paths and contents. |
| `POST /v1/instances/{key}/resume` | Takes an empty body. A missing key returns `404`. A completed instance still succeeds and an instance with a lost reply stays unknown without reconciliation evidence. |
| All routes with absent or incorrect bearer credentials | `401`. |

The process fixture logs each invocation and its exact argument vector. Eight
parallel requests share a key and body. A conflicting request uses a second
valid and independently granted operation, which is also submitted under a fresh
key as a positive control. The proof also sends semantically identical JSON
with different bytes under the existing key.

`CloseIssue` has an exact process grant and an empty resource allowlist. The
HTTP proof accepts either a finished non-success result or `403` for the
denial because the denial envelope is unspecified. The argv ledger must stay
unchanged. For reply loss, `CreateIssue` records its call and exits before
emitting JSON. The proof then enables successful replies so any replay of the
operation would be visible in the ledger and could change the result.
