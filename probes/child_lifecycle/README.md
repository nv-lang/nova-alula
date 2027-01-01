# ChildLifecycle

The owner reserves one to three distinct tickets before work starts. Pin
`required`, the ordered `tickets`, `program` and `folder` with that decision.
Use the standard Process registry in ../pilot040/process-registry.md.
For each zero-based index i, grant exactly six commands. For example,
`spawn0` grants argv ["spawn", tickets[0]] with empty stdin. The remaining
operations are wait, archive, stop, clean and verify, with the same suffix
on the grant name only. The driver receives no path from the machine.

The machine issues all starts before waiting. A completed operation needs
exit 0, neither stream truncated and stdout exactly `operation:ticket`
without a newline. A bad receipt skips all further effects on that ticket,
drains confirmed siblings and prevents Closed. A lost Process outcome can
stop the executor itself. Reconcile from the owner's durable records before
proceeding. Never infer that a missing answer permits a second spawn.

Starts overlap, but waiting and cleanup follow reservation order. A running
deadline delivered as a Process failure means Unknown, even if the worker
later exits. Check process-status and the private ticket before cleaning
up. No deadline is evidence that a worker stopped. A ready sibling may
wait behind an earlier ticket until its wait returns.

## Driver obligations

* Reserve privately, exclusively and durably. Bind each ticket to the
  project, parent, host, policy and unique scratch before starting. Confirm
  a distinct child and environment and persist the binding before success.
* wait requires a saved final report. For edits also require the integrator's
  acceptance and the integrated revision in the release branch. Preserve
  changes on uncertainty. For read-only work compare with the original.
* Recheck ownership before each effect. Archive, then stop. Clean only the
  owned, inactive copy. Use the environment manager for managed copies.
* verify independently observes the archived idle child, saved report,
  stopped worker and absent scratch. A prior clean receipt is insufficient.

The parent must require Closed and compare the returned ordered tickets
with its original reservation. An absent instance, Unknown, shortened list
or changed order cannot complete the batch. The machine cannot enforce this
on a caller that bypasses it or authenticate a dishonest executable.

## Linux acceptance

From the repository root with Git, Python 3 and strace installed:

```sh
python3 -IB probes/child_lifecycle/batch.py /absolute/path/to/alula
python3 -IB probes/child_lifecycle/proof.py /absolute/path/to/alula
```

Both use local doubles. They never start real agents. The tests cover the
ordered calls, failure at each stage, malformed plans and two resume passes.

## BB transport probe

Run `python -IB probes/child_lifecycle/transport_test.py` for isolated
tests of archive, stop and verify. The BB-specific probe in transport.py
is limited to dedicated unmanaged directories. It checks the owner's
private ticket, a saved report and the live BB binding. Verification brackets
a fresh BB observation with two checks for scratch absence. The scratch
parent must remain accessible. The probe never removes files, starts agents
or decides whether a change was accepted. An incomplete effect marker
requires reconciliation. Do not remove it to retry.

For managed Git worktrees route archive, stop, clean and verify to
`managed.dispatch` with the same ticket and receipt format. Pin branch,
head, worktreeRoot and a separate scratch path as specified in managed.py.
The owner handles spawn, wait and removal of its private scratch. Only BB
retires the worktree. Allow 900000 ms per Process. Clean polls for up to
480 seconds before refusing further waits. Verification requires destroyed,
removed, no recovery flag and two observations of both paths being absent.
Test with `python -IB probes/child_lifecycle/managed_test.py`.

During clean only, BB can transiently report status error with phase
teardown. Keep observing only with the original path and archive identity,
confirmed archive and stop receipts, teardown status running and
needsRecovery false. Phases may repeat or advance within the original
deadline. Any regression fails. This observation alone never proves removal.

## Work tickets with a confirmed fast-forward

The owner reserves the work policy before issuing a child. Keep the
ticket directory, Alula instance and release checkout under the owner's
exclusive control, separate from the child. Never import these records
from the submitting worker. Serialize release updates with cleanup.
The transport checks the local release checkout. It cannot certify a
remote push or protect an owner directory writable by the child.

For work, accepted and merged must both be true. Pin head to the exact
child commit. Include a work object with the following fields:

* repo and branch identify the canonical local release checkout and short
  branch name. base is the pre-merge SHA. Both revisions use SHA-1 Git IDs.
* patch is the SHA256 of the bytes from
  `git diff --no-ext-diff --no-textconv --no-renames --binary --full-index BASE HEAD --`.
* instance, artifact, snapshot, base and evidence match the executor's
  merge receipt. receipt is the SHA256 of its exact bytes. reports lists
  the canonical report paths in review policy order.
* reviewer is independent of the child and its parent. reviewSnapshot
  identifies the decision snapshot, distinct in purpose from the later
  merge snapshot. Store the exact event bytes hashed by the executor as
  `<ticket>.accept` next to the ticket. This profile uses the candidate
  commit in the decision, not a patch digest.

The final instance must have the matching review and merge events in
order. A decision alone cannot replace the merge receipt. Branch movement or a changed
decision requires separate reconciliation. No operation here merges code.

Run `python3 -IB probes/child_lifecycle/work.py /absolute/path/to/alula`
on Linux. This combines the real executor and a private Git fast-forward
with a simulated BB log and simulated environment operations.

## Managed selective transfer on Linux

By default the release candidate must equal the child head. To select a
different candidate explicitly, set work.transfer to its full commit ID
before review. Keep head pinned to the original child. The patch, review
and merge receipt cover the actual release candidate. Both commits must
descend from base. There is no fallback from a failed exact check.

Quiesce all writers through teardown. With the child still at head,
preserve a self-contained `git bundle create /owner/TICKET.bundle HEAD` in
the private ticket directory. Persist the bundle before review. Include
the exact bytes of transfer.document(data, bundle, git) last in reports
after the test results. The git callback returns raw Git stdout from the
release repository. The reviewer must inspect the retained, edited,
added and identical paths, including deletions. A common path alone
cannot prove that particular lines were accepted.

Before cleanup the probe imports the bundle into an empty bare repository,
checks connectivity and recomputes the inventory and bundle digest.
The bundle remains with the owner. This profile covers committed UTF-8
paths with ordinary Git blobs. Changed gitlinks and disjoint path sets
require manual reconciliation. External objects such as LFS content
need separate preservation. Keep the unmanaged profile on exact commits.
