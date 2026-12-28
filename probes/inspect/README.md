# Inspect one Alula machine step

```sh
source ~/.bb-scratch/alula-0.35.2/env.sh
mkdir -p target
nova-heavy-slot --targeted nova build src/alula.nv --strict-effects --toolchain clang -o target/alula
target/alula inspect examples/retry.alula.md probes/inspect/snapshot.json probes/inspect/start.json --json
python3 -B probes/inspect/proof.py target/alula
```

`alula inspect MACHINE SNAPSHOT EVENT [--json]` accepts a checked Alula
source file or a compiled tree. Registry, journal and library lookup follows
`alula run`. The command reads the three files and prints a report to stdout.
It evaluates the machine in memory with the deterministic scripted tool host.
`new_id` is seeded from the event timestamp. Unscripted custom tools fail
through the normal interpreter path. Party requests, cancellations, journals,
saves, nested signals and finishes are recorded as plans.

Pass the machine state in its lossless snapshot format (`state`, `started`,
`input`, `data`, and optional `taken`), or pass an engine snapshot with that
object nested under `state`. The sample is a pre-start snapshot. For a started
machine, use a real snapshot or the `after` object from an earlier inspection.
The evaluation covers the machine step. Engine-level request admission, delivery,
version pinning and persistence are outside that step. Supply the event envelope
as it would reach the machine.

The event file contains one JSON object. Set `kind` to `input`, `progress`,
`answered`, `refused`, or `expired`, and give it a `name`. Supply `input`
as a string in the event's wire format. For a JSON payload, encode the payload
as a JSON string inside the event object. For a request event, supply its
`request` ID. Optional `id`, `trace`, and `input` strings default to empty.
Optional integer `step` and `at` (epoch milliseconds) default to zero.

With `--json`, stdout is a single object:

| Field | Meaning |
| --- | --- |
| `machine` | Name from the loaded machine |
| `transition` | `go` if the interpreter returns a new state value, including a same-state update, or `stay` |
| `before`, `after` | Machine state objects. On `stay`, `after` equals `before`. |
| `matched_rows` | Row IDs selected during the step, in execution order, such as `Review#2`, `common#1`, or `end:Accepted#1`. Includes automatic transitions and any held outcomes replayed by the step. |
| `planned_orders` | Ordered records with a `kind` of `journal`, `send`, `cancel`, `signal`, `finish`, `refusal`, or `save`. |

A step that ignores, rejects, or faults on an event still produces a report
and exits 0. For example, an unrecognized signal gives a journal plan with
code `event_unknown`. Invalid machine, snapshot or event documents exit 1.
Usage and file-read errors exit 2. Without `--json`, the same information is
printed as a labeled report.
