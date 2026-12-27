# Pilot successor handoff

The integration seam uses the Pilot key (session, predecessor). The
predecessor is first for Start and the previous run's basename for Next
or Park. The test binary uses a caller-supplied stable intent identifier
and request body. The host must persist both before attempting handoff
and reuse them when recovering. The enclosing session and resource
directories must be private.

From this directory with the pinned Linux Nova SDK:

    nova build main.nv -o /tmp/pilot-handoff-036
    python3 -I proof.py /tmp/pilot-handoff-036

A reservation allows one stable intent to proceed to the admission
journal. Recovery may reacquire the same reservation. A transport call
requires the journal's live permit. An unknown result after admission
does not allow another call. Reuse of an admitted identifier with a
changed body is a conflict. The fixtures terminate the process after the
claim, after admission, and after the mock transport call. They also
exercise a recorded lost response and twelve concurrent replays.

The mock transport appends one durable record per send. The probe does
not call bb, change Pilot or prove the behavior of an external provider.

## Replay through Pilot and the bb double

The frozen Pilot fixture from the integrator must contain intent.py,
tests/handoff.sh and target/pilot. Run:

    bash pilot_integration.sh /path/to/frozen /tmp/pilot-handoff-036

The script copies the fixture and redirects its one delivery point
through Alula. The launched executable is the bb double created by
handoff.sh in the disposable test directory. Alula passes the frozen
body bytes over the child stdin and records the delivery outcome.
The test repeats the original Pilot recovery and additionally invokes
the gate directly after a lost response. Exactly one Start and one Next
reach the double. The production integration remains a separate change.

## Selectel replay with native Pilot f8378f4ca

Use the integrator's `pilot-f8378f4ca.tar` and `local-oracle.tar` and the
Linux x86_64 Nova Oracle release archive for Alula. Verify the three input
archives in the directory containing them.

```sh
sha256sum -c <<'SUMS'
1bd3036a8f3b0a1bc16336db880c968b3f301f2467d44aaac55e09ea27ef1b6d  pilot-f8378f4ca.tar
5f1177edd85e2c46308d2f3e0712b00b36162f121b89b868ffd1c8722f910c0e  local-oracle.tar
677a8c484cc92d0eb519c5e87cbb8c20701364d2c4861d3f5a6ea91c35283f57  nova-oracle-0.1.19-linux-x86_64.tar.gz
SUMS
test "$(git get-tar-commit-id < pilot-f8378f4ca.tar)" = f8378f4ca62d5495ef43bcdeeb7e3608c3a85ce2
```

The Pilot archive reproduces byte for byte with
`git archive f8378f4ca62d5495ef43bcdeeb7e3608c3a85ce2 scripts/tools/carina_pilot`
in the integrator's Nova checkout. The integrator prepared
`local-oracle.tar` with its local compiler, standard library and
`compiler-codegen/nova_rt`. Its `nova` executable has SHA-256
`c7f0ed5af3ffc7ddba9b2a6ac56cba7ccc669796f9a1a66307ee70ace9ddbe77`.

Set `archives` to that directory by absolute path and `pilot_repo` to the
Nova checkout containing the pinned Pilot commit. The final scenario in
`tests/managed.sh` resolves focus key `L001` through the sibling
`carina-examples-118.tsv`. The archive contains only the Pilot subtree,
so recover the catalogue from the same commit before running the tests.
From the Alula Git
checkout, use a detached worktree so Nova can resolve the probe's relative
package dependency. Build Pilot with the integrator's SDK and its archived
lockfile, which pins Alula 0.35.0 at
`674e907c3923e6b4d1fd387d31b3cd33d48ca5dc`. The external probe uses
Alula 11b76be and the release SDK.

```bash
set -euo pipefail
scratch=$(mktemp -d "$HOME/work/pilot-f8378-replay.XXXXXXXX")
git worktree add --detach "$scratch/alula" 11b76beae7cc8c122f5cdc596853744b01c7739f
mkdir "$scratch"/{pilot,pilot-sdk,alula-sdk}
tar xf "$archives/pilot-f8378f4ca.tar" -C "$scratch/pilot"
tar xf "$archives/local-oracle.tar" -C "$scratch/pilot-sdk"
tar xf "$archives/nova-oracle-0.1.19-linux-x86_64.tar.gz" -C "$scratch/alula-sdk"
p="$scratch/pilot/scripts/tools/carina_pilot"
git -C "$pilot_repo" show \
    f8378f4ca62d5495ef43bcdeeb7e3608c3a85ce2:scripts/tools/carina-examples-118.tsv \
    > "$p/../carina-examples-118.tsv"
echo "c9446f091bafa81088bb24374c9d5a90fa93326c09f978e0806330014ef1f0c7  $p/../carina-examples-118.tsv" \
    | sha256sum -c
(
    cd "$p"
    cp -a "$scratch/pilot-sdk/compiler-codegen" .
    export NOVA_STD_PATH="$scratch/pilot-sdk/std"
    mkdir -p target
    nova-heavy-slot --targeted "$scratch/pilot-sdk/nova" build src/main.nv -o target/pilot
)
(
    source "$scratch/alula-sdk/nova-oracle-0.1.19-linux-x86_64/setup-env.sh"
    cd "$scratch/alula/probes/pilot_handoff"
    nova-heavy-slot --targeted nova build main.nv -o "$scratch/handoff"
    python3 -I proof.py "$scratch/handoff"
)

export GIT_AUTHOR_NAME='Pilot Test' GIT_COMMITTER_NAME='Pilot Test'
export GIT_AUTHOR_EMAIL='pilot-test@example.invalid'
export GIT_COMMITTER_EMAIL='pilot-test@example.invalid'
unset PILOT_ALULA_HANDOFF
bash "$p/tests/cycle.sh" "$p/target/pilot" "$scratch/cycle"
bash "$p/tests/managed.sh" "$scratch/managed" "$p/target/pilot"
bash "$p/tests/handoff.sh" "$scratch/handoff-native" "$p/target/pilot"
PILOT_ALULA_HANDOFF="$scratch/handoff" \
    bash "$p/tests/handoff.sh" "$scratch/handoff-probe" "$p/target/pilot"
```

The native archive uses the executable hook `PILOT_ALULA_HANDOFF` for
`deliver SESSION KEY THREAD ABSOLUTE_BB`. Its test creates the local
bb double. The shell-fixture wrapper above targets the earlier delivery
implementation in `series-action.sh`.

The standard Alula CLI at 11b76be returns exit code 2 and
``alula: unknown command `deliver` (try `alula --help`)`` for that argv.
Its executor takes `start MACHINE --registry FILE --config executor.toml
--input input.json` and `resume INSTANCE-ID`. The probe settles an Alula
admission against the frozen intent, returning 0 for an applied send and
3 when the response is lost or replay is denied. The CLI's exit code 3
for `start` denotes a pending instance. The replay covers the local
double. The Codex writer of `.rotation` remains unverified.

## Two-phase CLI on Linux

Run both commands from the same private, durable working directory on a
local filesystem that supports directory fsync. Keep that directory and its
`.alula` tree under the caller's exclusive administrative control. Before
invoking Alula, Pilot must durably record the chosen ID with the reservation
and freeze the command paths, inputs and Process grant for that intent.

```sh
alula prepare machine.alula.md --id "$instance" --registry registry.md --config executor.toml --input input.json
alula resume "$instance"
```

The ID has 1–128 ASCII letters, digits, underscores or hyphens. The
`i-` prefix belongs to the existing `start` allocator. Preparation
publishes the pinned machine, registry, config, input and initial engine
snapshot as one directory entry. Before the rename, the executor reloads
the initial snapshot and checks both pins. After the rename it syncs
`.alula` and the working directory. Exit 0 with empty stdout confirms
durable preparation. Retry the same command after interruption or contention. The
command paths and file contents must match the published instance. Conflicting
preparation fails and leaves the published instance intact.

Only `resume` applies input and dispatches. The existing per-instance lock,
Process authorization, admission journal and unknown-outcome recovery apply.
If Pilot receives no transport receipt, it must preserve the same reservation
and ID. A Process `Completed` value reports the child exit status. It carries
no delivery guarantee. In particular the ProcessStand fixture returns
`finished Done` for exit 1, which Pilot must treat as unknown without a
receipt. A killed executor with an admitted foreground call and no stored
outcome reports unknown on resume without relaunching the command.

Run the Linux crash and contention proof with
`python3 -I probes/pilot_handoff/prepare_proof.py path/to/alula`. It builds a
test-only rename interposer with `cc` and uses a local command double that
checks the seven arguments and exact stdin bytes. The proof injects a
snapshot publication error, a snapshot directory sync error, an unpinned
snapshot and a working-directory sync failure.
