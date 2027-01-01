# Queue of prepared instances

Run from the owner directory on Linux. Use the exact contents of
`.alula/alpha/artifact` from the trusted preparation in place of the sample digest.
Pin the exact plan bytes independently before submission.

```json
{"version":1,"items":[{"id":"alpha","artifact":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","action":"run"}]}
```

```sh
alula queue plan.json --sha256 "$PLAN_SHA256"
alula queue plan.json --sha256 "$PLAN_SHA256" --watch-ms 30000
```

The plan allows 0 to 256 distinct prepared IDs and at most 128 KiB.
`hold` skips an item. A missing publication waits for the next pass.
The empty plan creates no instances. The executor checks all visible runnable
bundles and snapshots before starting the first item. It checks forks, replies
and failures for the parent and children. Missing or unproven coverage stops
the batch. An unconditional whole reply or a defined fallback can cover a case.
This structural check does not prove termination. For comparison,
[AWS Choice](https://docs.aws.amazon.com/step-functions/latest/dg/state-choice.html)
allows omitting the default and can fail at runtime if no condition matches.

Each invocation visits items sequentially. Run concurrent passes in the same
trusted owner directory for parallel work. Three durable claims limit admission
across passes. Each dispatch rechecks the plan under the allocator lock.
Withdrawing it cannot undo an effect already admitted. Lost replies retain a
claim for reconciliation by the same ID and artifact. Keep the claim files intact.
By default direct resume and other roots do not share this limit.
The queue never supplies a signal, review or merge confirmation.

The optional watch window accepts 1 through 86400000 milliseconds. Missing
publications, busy instances, capacity and timers trigger another pass after
25 to 400 ms of backoff. The CLI writes one final report. Interactive waits
and unknown effects alone do not keep the watcher alive. Replacing the plan
with different bytes stops observation with exit 1. Adding a new ID requires
a newly pinned plan. The wall-clock window limits starting another item,
including on the first pass. An admitted item can finish later. Independent
watchers are still needed to run blocking commands concurrently.

For prepared foreground process checks without children, set the following
in each executor.toml before prepare. Use the same existing canonical directory
owned by the operator across all participating roots. The config is pinned.

```toml
slot_root = "/absolute/path/to/shared-pool"
```

With this option queue and direct resume share three claims. The key binds the
canonical instance root, ID and artifact. Use prepare instead of start. Keep
the pool and instance directories in place. Unconfigured callers are outside
the pool. The limit covers admissions, not OS descendants.

An unconfirmed foreground refusal keeps the claim. Queue reports
`termination_unconfirmed` until evidence permits release. There is no automatic
expiry or administrative clearance command. An operator must investigate
when the executor lacks reliable evidence.
For a single outstanding admitted foreground command lacking settlement or
an admitted child without a verified terminal snapshot (missing, torn or
bound to another call), queue returns `unknown` with state and request
without restarting the engine. A restored child snapshot goes through ordinary
reconciliation. Run `python3 -IB probes/queue185/nested.py /absolute/path/to/alula`
to check that recovery path.

The JSON response has version 1, sha256 and ordered items with id, artifact,
status, state, request and reason. Exit 0 covers completed and held items. A completed
machine can answer Failed. Check the actual outcome before acceptance.
Exit 3 means missing or stopped work, including pending input, a timer, a busy
instance, capacity or uncertainty. Exit 1 takes priority for errors and refusals.
A failed bundle preflight returns 1 without a report. Invalid arguments,
plan bytes or digest return 2.

Run `python3 -IB probes/queue185/proof.py /absolute/path/to/alula` with Git,
strace and a C compiler. The test driver and local effect double are fixtures.
No project worker participates in dispatch.

## Linux process group evidence

For a prepared foreground check with a shared pool, add
`slot_isolation = "cgroup-v2"` before preparation and run the CLI in a
dedicated writable delegated systemd scope. This profile needs a unified
hierarchy with cgroup.kill. It assumes trusted commands that cannot move
themselves out of the delegated subtree or modify owner evidence. It does
not isolate a hostile program. If setup fails after admission, the outcome
remains unknown. There is no fallback launch.

The payload inherits a fresh group. The observer moves out before the runner
stops remaining descendants. The executor checks
[cgroup.events](https://docs.kernel.org/admin-guide/cgroup-v2.html) for
`populated 0`, removes the groups and persists a receipt before settlement.
It binds the canonical directory, start record, artifact, request, due time
and input. A timeout with this evidence can release capacity while the
machine still reports refusal. Losing the receipt or substituting another
instance's receipt leaves termination unconfirmed. This does not resolve
unknown business effects or clear an older unisolated launch.

```sh
systemd-run --user --scope -q -p Delegate=yes python3 -IB probes/queue185/proof.py /absolute/path/to/alula --delegated
python3 -IB probes/queue185/supply.py /absolute/path/to/alula
```

The second probe uses 28 fixed input records. Append `--validate-input` to
prepare to check the captured input and its invariants before publication.
The evaluator denies tool calls. Failed input checks return 2 even when the
same ID already exists. The probe checks nine rejections without publication,
then verifies the other 19 ordered answers and repeats without service admissions.
It tests policy decisions independently of OS process observation.

## Three concurrent observers on Linux

Run `python3 -IB probes/queue185/proof.py /absolute/path/to/alula --pool`
for the complete fixture, including the owner setup. Use private directories
under one trusted owner. Configure each manifest-based foreground check with
the same absolute `slot_root` and `queue_session = "demo"` before prepare.
The shared directory bounds admissions across cooperating instances to three.
Direct resume of a session member is refused. Prepare every item before publishing.

The exact version 2 fields are shown in [pool.py](pool.py). Use canonical absolute
paths for `root` (current working directory), `slot_root` and `repo` (the folder
in every grant). Use the full Git HEAD, SHA-256 of the executor bytes in
`executor`, and stable word identifiers for owner, session and batch.
The owner writes the batch to `.alula/current` and identical bytes to
`.alula/pool.binding` and `SLOT_ROOT/demo.parent` in this order, without LF:

```text
OWNER SESSION BATCH SHA256(ROOT_PATH) SHA256(SLOT_ROOT_PATH)
```

All digests use lowercase hexadecimal. Start at generation 1 with empty
`previous`. Each item carries the prepared id, artifact, action (run or hold)
and a unique SHA-256 key supplied by the owner. The owner is responsible for
deriving the key from the task inputs. Keep the existing ordered prefix of
ids, keys and artifacts. Actions can change. Append new items up to 256 total.
Advance by one generation and set `previous` to SHA-256 of the exact old plan.

```sh
alula queue-publish plan.json --sha256 "$EXPECTED"
alula queue-pool demo --watch-ms 60000
```

Publication saves the generation before replacing the current plan. A retry
with identical bytes can finish an interrupted update. A different successor
conflicts. Preserve the history and pointer. The publication lock also covers
the last plan and HEAD check and the durable process admission. Cooperating
writers must serialize changes to the control files and checkout under that
same lock (`.alula/publish-demo.lock`). External Git changes are detected
at checks only. The files are trusted local state, not authenticated storage.

The three observers poll with a 50 to 400 ms backoff. Idle observers stay
available for later publications. Presence of any of `.alula/watch.stop`,
`.alula/stop` or `.alula/accepted`, or a changed binding or HEAD, blocks
new admissions. Work already admitted may finish after the observation
window. The parent waits for its workers. Exit 3 with observer `stopped`
or `window_elapsed` describes observation only. Exit 1 indicates an error,
2 invalid arguments. Check instance journals for outcomes. No observer
approves a change, sends a new batch or clears uncertain work by age.

## Queue version 3 on Linux

Add one field, `task_root`, to version 2 and set version to 3. Use a canonical
absolute batch directory. Its `base` and `run/base` must each contain the full
repository HEAD followed by one LF. Keep the same root for all generations.

Run `alula queue-key ABSOLUTE_TASK_DIRECTORY` on a prepared input directory.
Use the printed lowercase SHA-256 as both the item key and the directory name
under `task_root/independent/`. The digest covers the concatenated lowercase
hex SHA-256 values of these exact UTF-8 files, in order, without separators:

```text
base
focus.owner
plan/focus
plan/overview
plan/1.task
plan/1.paths
plan/1.check
plan/accept
```

Files must be regular and at most 128 KiB each. The task base must match the
batch. List one relative ASCII file name per LF-terminated line in 1.paths.
Use letters, digits, underscore, dash, slash and dot. No leading slash, dot
or dash, repeated dots or slashes, hidden components or trailing slash.
List up to 256 paths per task and 4096 across the entire generation, including
held items. Exact duplicates and ancestor/descendant pairs stop publication
regardless of order. This does not restrict process
writes. Keep the inputs immutable and serialize any updates with publication.
The owner still binds each key to the prepared artifact and authorized command.
The executor checks file identity, not the meaning of free-form instructions.

Run `python3 -IB probes/queue185/proof.py /absolute/path/to/alula --tasks`.

## Coordinator freeze (version 4, Linux)

Use a new owner-controlled session. Start with the version 3 shape, set
`version` to 4, and provide at least one item. Every item must use
`action: "hold"` and add a single `origin` object with these fields.

| Field | Required value |
|---|---|
| kind | `CoordinatorFreeze` |
| wave, attempt | Owner-assigned positive integers up to 2147483647 |
| slot | 1, corresponding to plan/1.* |
| resolution | Boolean selecting the task's resolution subdirectory |
| source | Eight-file key of the selected directory |
| git | SHA256 of /usr/bin/git |
| rights | SHA256 of the exact plan/1.paths bytes |
| patch | SHA256 of the exact plan/1.patch bytes, nonempty, at most 1 MiB |
| tree | Git tree ID after applying this delta alone to head |

Both focus.owner files must equal the plan owner followed by LF. The
selected paths must match the original task byte for byte. Rights extensions
are outside this profile. Keep the private .alula directory outside the
repository. Publish using queue-publish with the SHA256 of the raw plan.
The executor uses an isolated Git index and object directory. Publication
requires the computed tree and actual changed paths to match the pins and
scope. Later generations preserve all earlier origins. Switching profiles
requires a separate session.

Read with `alula queue-origin SESSION ID --sha256 PLAN_SHA256`. On success
the result is the lowercase SHA256 of the following UTF-8 bytes with no
trailing newline in the hash input, followed by LF on stdout.

```text
alula-coordinator-freeze-v1
PLAN_SHA256
ID
```

The reader checks the current pointer, history, owner controls, task inputs
and prepared bundle. It relies on the protected history for the Git result.
Exit 3 without output means unconfirmed, including lock contention. An
absent author receipt never selects this mode. This records responsibility
for specific bytes. It does not prove original authorship, independent
review, or permission to merge. The owner must protect the reservation
and supply the expected plan pin independently of the submitter.

Run `python3 -IB probes/pilot040/freeze.py /absolute/path/to/alula`.
