# Alula 0.40.0 examples

These small machines and their tests illustrate the language. The Nova test module `alula.examples` embeds the core examples. The CLI also runs the scenarios in `chat/`, `admission/` and `pins/`.

```powershell
# Load the Nova Oracle environment first: "Build and check" in the root README.md (the version is pinned in oracle.pin)
New-Item -ItemType Directory -Force target | Out-Null
nova build --strict-effects --toolchain clang src/alula.nv -o target/alula.exe
target/alula.exe --version           # CLI 0.40.0, machine format 0.38
target/alula.exe test examples        # 117 tests (68 core, 39 chat, 6 admission, 4 pins)
```

## Checking a release pin

Run `target/alula.exe test examples/pins` with Alula 0.40. The
[Pin machine](pins/pin.alula.md) checks both strings with
`is_lower_hex(value, 64)` before comparing them. Two copies of `af`
produce `Malformed`. Two different valid digests produce `Different`.
The caller supplies the protected expected digest and the independently
computed digest of the delivered file. This check alone says nothing
about who supplied either string.

## Retry and progress

Run from the repository root. The [step test](tests/retry-silent-rerun.alula.test.json)
checks that a timeout replaces the open request with `agent-2`. A later
answer to that request takes [Retry](retry.alula.md) to `Review`.

What happens if the only available event is a timeout?

```powershell
target/alula.exe verify examples/retry.alula.json --scenario examples/retry-timeout.scenario.json --progress
```

Expect exit **1** and a cycle through `Ask#2`. The [scenario](retry-timeout.scenario.json)
starts in an active `Ask` and supplies no answer. The checker explores the table
in memory. A planned `send` does not contact an agent. The result applies only to
the supplied events. With `"initial": "Ask"` the machine would still be waiting
for its start event and the timeout would select no row.

## Example catalog

`registry.md` and `journal.md` are the host "examples": the program takes them from the folder of the machines (spec 7a, AL-113; the form is in [src/machine/README.md](../src/machine/README.md)). The language itself holds
one primitive (`new_id`) and 35 journal codes; the host of the examples adds the primitive `close_agent_turn` and 51 codes of the machines below (24 of the former examples, 20 of the new tables and 7 of `chat`, which also keeps them in its own `chat/journal.md`).

| Machine | File | What it shows | Tests (`tests/`) |
|---|---|---|---|
| `Admission`, `SplitAdmission` | [admission/](admission/README.md) | a single decision over a snapshot and a counterexample with flags from different observations | 6 in `admission/` |
| `Calc` | `calc.alula.json` | operations, forks, every kind of action, a definition, a parameter of the project | `calc-*` 4 |
| `Gate` | `gate.alula.json` | an agent turn, the library "Pause" written out, a stop and a halt of a human | `gate-*` 5 |
| `Lenses` | `lenses.alula.json` | a set of parties | `lenses-*` 3 |
| `Variants` | `variants.alula.json` | answers by the forms of an enumeration, a retry, a term | `variants-*` 5 |
| `actions` | `actions.alula.json` | the actions of the rows, the primitive `close_agent_turn` of the class `acting` | the tests of `machine_run` |
| `caller`, `callee` | `caller.alula.md`, `callee.alula.md` | a nested machine called by a parent: the protocol of the call, restarts, a stop, a cancel | `nested-call-*` 17 |
| `fan` | `fan.alula.md` | a set of nested calls with a limit | `nested-set-*` 9 |
| `Echo` | `echo.alula.md` | a party of a free input (no gate, no request), the destination `same` | `echo-*` 3 |
| `Retry` | `retry.alula.md` | the column `rerun` at the destination `same` of an agent and of a gate | `retry-*` 4 |
| `Verdict` | `verdict.alula.md` | an enumeration with fields: the forms `Accepted { score }`, `Rejected { reason }`, `Unsure` | `verdict-*` 3 |
| `Router` | `router.alula.md` | the exhaustion of a fork by the type and the row `else` with `fork_no_match` | `router-*` 4 |
| `Pausable` | `pausable.alula.md` | the library "Pause": stop, continue, halt | `pause-*` 3 |
| `Keeper` | `keeper.alula.md` | a gate (the kind `gatekeeper`, the column `setting`) with two signals | `keeper-*` 3 |
| `Batch` | `batch.alula.md` | a set of nested calls to the machine `callee`, the limit 2 | `batch-*` 3 |
| `Спросить` | [service-ru/ask.alula.md](service-ru/README.md) | a party of the kind service against a Russian registry v2 whose types and fields take their JSON names from `## Имена` (its own folder with its `registry.md`; the live proof is a test of `src/service_link`) | — |
| `ChatSession` | `chat/chat.alula.md` | the demo machine: one conversation with an agent, waiting, answer, refusal, cancel, timeout (its own folder, [chat/README.md](chat/README.md)) | `chat/tests/chat-*` 39 |

The new tables (`Echo` ... `Batch`) are written in English; the tests are `test/0`. Run one: `target/alula.exe run examples/echo.alula.json examples/tests/echo-signals.alula.test.json`.
The machines of the product CrewHarness and of the methodology are not here: they are the data of their owners (the CrewHarness repository, `machines/`).

The [local service example](../probes/local-service/README.md) has its own typed registry and fixture tests.
