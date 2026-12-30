# One pass over prepared instances

Run from the owner directory on Linux. Use the exact contents of
`.alula/alpha/artifact` from the trusted preparation in place of the sample digest.
Pin the exact plan bytes independently before submission.

```json
{"version":1,"items":[{"id":"alpha","artifact":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","action":"run"}]}
```

```sh
alula queue plan.json --sha256 "$PLAN_SHA256"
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
expiry or administrative clearance command. An operator must investigate.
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
