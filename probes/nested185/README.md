# One local parent and a terminal child

From this directory on Linux, put the candidate CLI on PATH and run

```sh
alula prepare parent.alula.md --id demo --registry registry.md --config executor.toml --input input.json
alula resume demo --yield-child
# Exit 3 with "child ready child-1". Run the next command in a new process.
alula resume demo
# Exit 0 with "finished Done" and 2.
```

The owner declares `leaf_child = "child.alula.md"` in the config. Use one
`leaf_NAME` per machine with a regular sibling file next to the config.
The filename stem uses ASCII letters, digits, underscores and hyphens.
Prepare expands the source into the stored config and pins its bytes.
Repeat prepare checks the sources again. Resume uses the stored copy.
Each child must finish on start without its own parties. A pending child
requires investigation. Resume never starts it again after admission.

`--yield-child` pauses after a new settlement before delivering the reply.
The next resume can yield at the next child. Without this option the
executor continues automatically. Exit 3 also covers waiting for input
and unknown outcomes. Check the message and the snapshot.

At a free input wait of a nested parent the local owner can use
`alula resume ID --signal NAME FILE --snapshot SHA256 [--yield-child]`.
FILE contains the signal input as JSON. SHA256 is the lowercase digest
of the exact current `.alula/ID/inst.snapshot` bytes. A stale digest
rejects the request under the instance lock. Re-read the snapshot after
an interrupted request. This interface assumes trusted local access.
It supplies no proof of an independent reviewer's identity.

From the repository root run `python3 -I probes/nested185/proof.py /absolute/path/to/alula`
for the regression suite. It uses private temporary instances and simulates
a missing settlement by removing the final journal line in one test.

## Protected review wait

Run `python3 -I probes/nested185/decision.py /absolute/path/to/alula` on
Linux. This test substitutes a local log exporter and synthetic decisions.
Its setup and assertions are test code. The running machine uses only
the standard CLI, machine files, registry, input and owner config.

The optional `review` setting takes one JSON object on one line. For
`review.alula.md`, add this line to the leaf binding, adjusting absolute
paths and identities before prepare.

```toml
review = {"version":1,"state":"Review","signal":"decide","owner":"recipient","reviewer":"auditor","after":7,"instance":"/work/.alula/test","source":"/trusted/events","reports":["/reports/one","/reports/two"],"candidate":"candidate","evidence":"evidence","reported":"","required":{"output":2},"output":{"approved":"decision"}}
```

The owner's policy is part of the artifact. The state must be waiting
for this free input with no open requests. `required` compares named data
with their JSON values. `candidate` names a text datum containing 40 or 64
lowercase hex digits. A nonempty `reported` names a second datum that
must agree. `evidence` names the lowercase SHA-256 of the concatenation
of each report's lowercase SHA-256 in the configured order, without
separators. Each report is a regular file of at most 256 MiB.

`output` maps the declared fields of the signal to exactly one boolean
`"decision"`, optional text `"candidate"` or `"evidence"`, and optional
literal `false` flags. A single boolean uses the engine's scalar encoding.
The CLI rejects direct `--signal` for the protected signal and direct
signals at the protected wait.

Use `alula resume test --decision 8 --snapshot SHA256` with the exact
current snapshot digest. The trusted exporter supplies `/trusted/events/8.json`
as an immutable regular file of at most 1 MiB with all write bits cleared.
Its directory must have no group or other write bits. Example event shape
with placeholders S, H and P for the candidate, evidence and snapshot.

```json
{"seq":8,"threadId":"recipient","type":"client/turn/requested","data":{"source":"tell","senderThreadId":"auditor","input":[{"type":"text","text":"ALULA_ACCEPT S H P"}]}}
```

Only `ALULA_ACCEPT` and `ALULA_REJECT` are decisions. Missing, stale or
inconsistent evidence leaves the review open. The sequence must exceed
`after` and the last accepted sequence from that producer. The producer,
sequence and digest of the exact event bytes commit with the transition
in the parent snapshot. After an interrupted reply inspect the current
snapshot and resume normally. A new snapshot requires a fresh decision.

**Trust boundary.** Only use a log projection published by an independent
trusted reader. The task worker must lack write access to the instance,
policy, exporter, event directory and their parent directories. The CLI
checks event metadata and file modes. It cannot authenticate a hand-written
file or prevent its owner from replacing it. The test exercises no live
account. The owner remains responsible for verifying report contents,
the identity of the build and actual deployment effects.

## Reading the current thread directly

Alternatively, replace `source` with an object containing exactly
`project`, `host`, `server` and `sha256`. The first three are the exact
IDs from `bb status --json`. The last is the lowercase SHA-256 of the
installed launcher named by the absolute `BB_CLI` environment variable.
This option has no file fallback. Use a trusted operator environment,
including the launcher, its interpreter, modules and PATH. The pin covers
the launcher file only. Keep the task worker out of that environment.

The CLI checks that the current thread is the recipient and that the
reviewer is its parent. It reads a single record with
`bb thread log --self --after-seq N --limit 1 --json`, where N is the
requested sequence minus one. The record must match the requested number.
The caller selects the event explicitly. There is no search for a later
decision or revocation. The stored digest covers the parsed event serialized
by the JSON codec. The file profile continues to hash exact file bytes.

## Observing an already updated local branch

For `merge.alula.md`, add a `merge` member to the review object, for example

```json
{"state":"Merge","signal":"merged","base":"base","root":"/work/release","branch":"release","git_sha256":"<sha256 of /usr/bin/git>"}
```

The input now includes `base`, the Git commit before the change. Use a
trusted, quiescent checkout with a full object store and the instance
outside it. Keep the checkout, Git configuration and filters under owner
control. The branch must be checked out at the exact reviewed commit.
The initial base must be an ancestor. A separate merge commit is ineligible.

After the owner updates the checkout, run
`alula resume ID --confirm-merge --snapshot SHA256` with the current
merge wait snapshot. The CLI rereads the last accepted decision, checks
the ordered reports, observes Git and checks the reports again. It writes
`merge-SHA256.json` in the instance and records the receipt digest alongside
the transition. The protected signal contains the observed `sha` and
`clean` boolean. Direct delivery via `--signal` is refused.

This command never requests a branch change. Git observations are separate
reads and cannot prove an uninterrupted history or identify the actor.
The owner must serialize changes. After an interrupted reply inspect
the snapshot and receipt before resuming.

Run `python3 -I probes/nested185/ledger.py /absolute/path/to/alula` on
Linux for a disposable Git repository and a local double of the two log
commands. The test itself performs one fast-forward and compares the
reflog before and after confirmation and replay.
