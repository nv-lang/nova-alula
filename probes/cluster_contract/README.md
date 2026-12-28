# Local Alula and Cluster acceptance

[Contract](../../docs/tasks/184-cluster-contract.ru.md)

Run on Linux from the Alula checkout. The probe uses the archived Cluster
2bf0095a68777678166660e224505ab5501877df, Oracle 0.1.19, clang, Bash,
Python 3, jq and the local Nova dependency cache. The Alula recovery fixture
starts disposable loopback HTTP listeners and a local fake receiver. Cluster
runs its local SDK and host checks. No live services are required.

```bash
mkdir -p .git/cluster-contract-work
bash probes/cluster_contract/proof.sh .git/cluster-contract-work/evidence
bash probes/cluster_contract/candidate.sh .git/cluster-contract-work/evidence
```

Use a new evidence directory on each run. Defaults are the Cluster archive,
public release checkout `alula` and public release executable `cli` under
`~/check037.dex5i1Bn`, plus `../integrated-cli` and `../generated-host`.
Use `CLUSTER_INPUTS`, `INTEGRATED_CLI` and `ALULA_MACHINE_HOST` to point to
copies. The scripts source `~/.bb-scratch/alula-0.35.2/env.sh`, run builds
through `nova-heavy-slot --targeted`, and restrict Git transport to local files.
The release CLI is pinned by binary hash and its source checkout by revision.
The evidence directory stores commands, exit codes, hashes and full stdout and
stderr logs. The archived Cluster tree is extracted and patched inside it.

The release patch updates the archive's Alula 0.36 gates and SDK dependency
to the public 0.37 revision 8ad4c72a7f687ff20f3e2cd907c7323e3bee72b1. The
archive already contains the public 0.37 Delivery pin. For the host build
the probe executes the prefix of upstream `build.sh` through the host build,
then runs `cluster check` directly. The optional candidate experiment uses
`git archive` of 1e4104c489567e006ec70653a4002924490734db for both its CLI and
embedded host. It checks the source, registry and journal bytes against the
integrated compile inputs and compares the compiled Delivery trees byte for
byte. The artifact includes the executor source identity, which differs between these builds. Its sole runtime source change is the artifact literal in the scratch
host's Delivery allowlist. It leaves the contract-ID check in force.

| Contract boundary | Executed control |
|---|---|
| Wait and owner | Cluster `tests/runtime/signals.nv` checks the same wait address after reopen, `stale_owner` on the old prepared commit, `stale_wait` on a superseded address, `revision_conflict` on a losing prepared step, and an authorized worker's answer after rejecting the operator's answer. The identical free-signal fixture runs on the integrated CLI. |
| Replay | Cluster compares receipt bytes and checks replay grants no permit, changed body and address conflict under the same ID, and outbox has one order and one claim permit. `parent.sh` uses SIGKILL after the receipt, then counts child results, claims and terminal commits directly from the durable records. Alula's admission fixture compares the journal bytes, counts the mock send independently and exercises changed-body conflict. |
| Deadline | Both CLIs run the same answer, cancel and expire policies. A copied expiry fixture substitutes 99 for 100 and must report `expected Expiring, got Running` on step 4. Cluster's host additionally tests deadline packing, invalid checkpoints and late completion. The SDK's handoff timer checks preserved address and uses a caller-supplied tick. |
| Delivery | The local Alula receiver appends and fsyncs before losing its reply. Recovery checks one receiver call, eight rejected receipt mutations, read-only GET, and explicit reconciliation returning issue 457 across restarts. Cluster's sender fixture checks one lookup recovery in each interruption window, none on a second pass, two total durable mailbox records across two letters, and no new wake permit from replay. The admission fixture separately checks one admission and one mock send in its six-process race. |
| Compatibility | The stock rebuilt host accepts the public contract and artifact pair. Replacing just the artifact pin in a scratch copy yields the Delivery assertion before policy execution. Two scratch compilations with the integrated CLI must produce the same candidate artifact. The optional host experiment checks the candidate pair, then substitutes the public artifact, the integrated artifact and a wrong contract in separate controls. |

The SDK handoff test serializes the timer in memory across reopening the
local profile. The SIGKILL tests cover receipt recovery in a different
scenario. Deadline fixture restart is interpreter restart with explicit
input time. There is no combined SIGKILL deadline test or distributed
scheduler here. Local Alula contention is between processes on one host.
Cluster tests use a local profile. Raft, remote delivery, cross-version 0.34
profile import and multi-node ownership are outside these results. The
candidate-only host check exercises the embedded engine. The SDK runtime
result stays attached to its public release dependency lock.
