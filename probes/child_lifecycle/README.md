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
