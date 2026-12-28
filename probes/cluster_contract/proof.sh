#!/usr/bin/env bash
# Run from any directory. The sole argument is a new evidence directory.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
[[ $# == 1 ]] || { echo "Usage: $0 NEW_EVIDENCE_DIRECTORY" >&2; exit 2; }
mkdir -- "$1"
out=$(realpath "$1")
inputs=${CLUSTER_INPUTS:-"$HOME/check037.dex5i1Bn"}
archive="$inputs/cluster-2bf0095a68777678166660e224505ab5501877df.tar"
release=8ad4c72a7f687ff20f3e2cd907c7323e3bee72b1
export ALULA_SRC=$(realpath "$inputs/alula")
export ALULA=$(realpath "$inputs/cli")
integrated=$(realpath "${INTEGRATED_CLI:-"$root/../integrated-cli"}")
gateway=$(realpath "${ALULA_MACHINE_HOST:-"$root/../generated-host"}")
unset ALULA_034_PROFILE
source "$HOME/.bb-scratch/alula-0.35.2/env.sh"
export GIT_ALLOW_PROTOCOL=file
export LC_ALL=C

run() {
    local label=$1 rc=0
    shift
    printf '%s cwd=%q' "$label" "$PWD" >>"$out/commands.log"
    printf ' %q' "$@" >>"$out/commands.log"
    printf '\n' >>"$out/commands.log"
    "$@" >"$out/$label.log" 2>&1 || rc=$?
    printf '%s\t%s\n' "$label" "$rc" >>"$out/status.tsv"
    if (( rc != 0 )); then
        tail -n 40 "$out/$label.log" >&2
        return "$rc"
    fi
}
has() { grep -Fxq -- "$2" "$out/$1.log"; }

cd "$root"
printf '%s\n' "3e8e823ed525721090a87c20ab223aee7ca44af5603caedb33906b13b7dd160e  $archive" | sha256sum -c
printf '%s\n' "a9663167eb46efaeb51f1fcfe9c5d99b52ccf53e93040676a71809e6b1e35892  $ALULA" | sha256sum -c
[[ $(git -C "$ALULA_SRC" rev-parse HEAD) == "$release" ]]
[[ -z $(git -C "$ALULA_SRC" status --porcelain --untracked-files=all -- src libs examples spec tools nova.toml) ]]
{
    git rev-parse HEAD
    git -C "$ALULA_SRC" rev-parse HEAD
    nova --version
    "$integrated" --version
    "$ALULA" --version
    sha256sum "$archive" "$ALULA" "$integrated" "$gateway" \
        docs/tasks/184-cluster-contract.ru.md "$here/release-037.patch"
} >"$out/inputs.log"

mkdir "$out/cluster"
cluster="$out/cluster"
tar -xf "$archive" -C "$cluster"
(
    cd "$cluster"
    git init -q
    git apply "$here/release-037.patch"
    run cluster-runtime nova-heavy-slot --targeted bash tests/runtime.sh
    has cluster-runtime '41 of 41 tests passed'
    has cluster-runtime 'PASS host timer: stale_owner old_wait=preserved duplicate=read late=stale_wait'
    has cluster-runtime 'PASS signals: same=unchanged missing=ignored again=opened check=opened renew=opened call=closed restart=2 orders=1 claims=1'
    has cluster-runtime 'PASS sender: two crash windows, same receipt, no second wake permit'
    has cluster-runtime 'PASS parent extended=true refused=false first=1 children=3 consumed=3 final=1'
    has cluster-runtime 'PASS local Runtime SDK'
    # Keep upstream staging and compiler commands through the host build.
    sed '/^# Узел кодирует/,$d' build.sh >build-local-contract.sh
    run cluster-build nova-heavy-slot --targeted bash build-local-contract.sh
    has cluster-build '151 of 151 tests passed'
)
policy="$cluster/machines/call_deadline.alula.md"
for scenario in answer cancel expire; do
    fixture="$cluster/tests/policies/call-deadline-$scenario.alula.test.json"
    run "integrated-deadline-$scenario" "$integrated" run "$policy" "$fixture"
    has "integrated-deadline-$scenario" ok
done
run integrated-signal "$integrated" run "$cluster/machines/signal_probe.alula.md" \
    "$cluster/tests/runtime/policies/signal-address.alula.test.json"
has integrated-signal ok
jq -e '(.steps[] | select(.event.name=="expire" and .event.input=="100") | .event.input) = "99"' \
    "$cluster/tests/policies/call-deadline-expire.alula.test.json" >"$out/early.alula.test.json"
rc=0
run integrated-early "$integrated" run "$policy" "$out/early.alula.test.json" || rc=$?
[[ $rc == 1 ]]
has integrated-early '  - step 4 (feed): state: expected Expiring, got Running'

run alula-recovery python3 -B probes/machine_api/recovery.py "$integrated" "$gateway"
has alula-recovery 'PASS CLI recovery: wrong receipt stayed unknown, valid receipt completed with one dispatch'
has alula-recovery 'PASS valid receipt: explicit resume returned HTTP 200 result 457, durable with one dispatch'
(
    cd probes/admit_probe
    run alula-admit-build nova-heavy-slot --targeted nova build main.nv --toolchain clang -o "$out/admit"
    run alula-admit bash proof.sh "$out/admit"
    has alula-admit 'admit proof: all passed'
    has alula-admit 'PASS 5 the transport has one line'
    has alula-admit 'PASS 5 the journal is one of three lines'
)

contract=sha256:4df6ecacfde444364fb323b18397c6ed63cd0afb0c58ae0f22560c8b55bff2e6
public_artifact=sha256:46ca002571a0e8c72f4ffc8200e0e68c1658cf6eeb4e553b214ddb8204401364
candidate_artifact=sha256:d9cdcc63012e1407fc273e3883714bd436015f0b019c905453cc242fdd50c6a7
printf '%s\n' "$contract" "$public_artifact" >"$out/public.pins"
cmp "$out/public.pins" "$cluster/target/machines/delivery.pins"
for attempt in 1 2; do
    stage="$out/candidate-$attempt"
    mkdir "$stage"
    cp "$cluster/machines/"{delivery.alula.md,registry.md,journal.md} "$stage/"
    sha256sum "$stage/"{delivery.alula.md,registry.md,journal.md} >>"$out/inputs.log"
    run "integrated-delivery-$attempt" "$integrated" compile "$stage/delivery.alula.md" \
        -o "$stage/delivery.alula.json" --manifest "$stage/delivery.manifest"
    has "integrated-delivery-$attempt" "alula: note: manifest contract $contract"
    has "integrated-delivery-$attempt" "alula: note: manifest artifact $candidate_artifact"
done
cmp "$out/candidate-1/delivery.alula.json" "$out/candidate-2/delivery.alula.json"
(
    cd "$cluster/target"
    run cluster-check ./cluster check
    has cluster-check 'PASS Deadline engine: boundary, before, cancel and late complete, settlement, foreign id, success'
    has cluster-check 'PASS Delivery: direct, reconciled, replay and invalid histories'
)
# Change only the artifact pin in a copy. The stock host must reject it.
mkdir "$out/stock-negative"
cp -R "$cluster/target/machines" "$out/stock-negative/"
printf '%s\n' "$contract" "$candidate_artifact" >"$out/stock-negative/machines/delivery.pins"
(
    cd "$out/stock-negative"
    ulimit -c 0
    rc=0
    run stock-rejects-candidate "$cluster/target/cluster" check || rc=$?
    [[ $rc != 0 ]]
    grep -Eq 'assertion failed|assert failed|Assertion failed' "$out/stock-rejects-candidate.log"
    ! has stock-rejects-candidate 'PASS Delivery: direct, reconciled, replay and invalid histories'
)
printf 'PASS local cluster contract controls (%s)\n' "$out"
