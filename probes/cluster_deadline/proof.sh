#!/usr/bin/env bash
# Run from any directory. The sole argument is a new evidence directory
# outside the checkout.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
[[ $# == 1 ]] || { echo "Usage: $0 NEW_EVIDENCE_DIRECTORY" >&2; exit 2; }
[[ ! -e "$1" ]] || { echo "Evidence directory exists: $1" >&2; exit 2; }
out=$(realpath -m "$1")
case "$out/" in "$root"/*) echo "Evidence directory must be outside $root" >&2; exit 2 ;; esac
mkdir -p -- "$out"
inputs=${CLUSTER_INPUTS:-"$HOME/check037.dex5i1Bn"}
archive="$inputs/cluster-2bf0095a68777678166660e224505ab5501877df.tar"
release=8ad4c72a7f687ff20f3e2cd907c7323e3bee72b1
export ALULA_SRC=$(realpath "$inputs/alula")
export ALULA=$(realpath "$inputs/cli")
unset ALULA_034_PROFILE
source "$HOME/.bb-scratch/alula-0.35.2/env.sh"
export PATH="$HOME/.local/bin:$PATH"
export GIT_ALLOW_PROTOCOL=file
export LC_ALL=C
nova_build() { nova-heavy-slot --targeted nova build --toolchain clang "$@"; }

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
expect() {
    local label=$1
    shift
    for line in "$@"; do has "$label" "$line"; done
}

cd "$root"
printf '%s\n' "3e8e823ed525721090a87c20ab223aee7ca44af5603caedb33906b13b7dd160e  $archive" | sha256sum -c
printf '%s\n' "a9663167eb46efaeb51f1fcfe9c5d99b52ccf53e93040676a71809e6b1e35892  $ALULA" | sha256sum -c
[[ $(git -C "$ALULA_SRC" rev-parse HEAD) == "$release" ]]
[[ -z $(git -C "$ALULA_SRC" status --porcelain --untracked-files=all -- src libs examples spec tools nova.toml) ]]
{
    git rev-parse HEAD
    git -C "$ALULA_SRC" rev-parse HEAD
    nova --version
    "$ALULA" --version
    sha256sum "$archive" "$ALULA" docs/tasks/cluster-contract.ru.md "$here/proof.sh" \
        "$here/release-037.patch" "$here/deadline.nv"
} >"$out/inputs.log"

mkdir "$out/cluster"
cluster="$out/cluster"
tar -xf "$archive" -C "$cluster"
(
    cd "$cluster"
    git init -q
    git apply "$here/release-037.patch"
    git apply --numstat "$here/release-037.patch" >"$out/release-037.stat"
)
[[ $(wc -l <"$out/release-037.stat") == 4 ]]

# The stage copies the SDK package as tests/runtime.sh does. The upstream
# signals test and the deadline extension live only in this disposable copy.
stage="$out/stage"
mkdir -p "$stage"/{sdk/src,kit-signals,kit-deadline,policies}
cp "$cluster/sdk/"{nova.toml,nova.lock.toml} "$stage/sdk/"
cp -R "$cluster/sdk/src/"{runtime,mail} "$stage/sdk/src/"
cp "$cluster/tests/runtime/held.nv" "$stage/sdk/src/runtime/"
cp "$cluster/tests/runtime/signals.nv" "$here/deadline.nv" "$stage/sdk/src/"
# The same patch as probes/cluster_contract, carried here so the probe is self-contained.
cmp "$here/release-037.patch" "$root/probes/cluster_contract/release-037.patch"
grep -Fxq "commit = \"$release\"" "$stage/sdk/nova.lock.toml"
kit() {
    local dir=$1 stem=$2
    "$ALULA" compile "$cluster/machines/$stem.alula.md" -o "$dir/$stem.json" \
        --manifest "$dir/$stem.manifest" --force 2>"$dir/$stem.notes" || { cat "$dir/$stem.notes"; return 1; }
    sed -n 's/^alula: note: manifest \(contract\|artifact\) \(sha256:.*\)$/\2/p' "$dir/$stem.notes" >"$dir/$stem.pins"
    [[ $(wc -l <"$dir/$stem.pins") == 2 ]]
}
# The kit compiler logs its own commands and exit codes like run.
kit_logged() {
    local label=$1 rc=0
    printf '%s kit %q\n' "$label" "$2" >>"$out/commands.log"
    : >"$out/$label.log"
    kit "$2" "$3" >>"$out/$label.log" 2>&1 || rc=$?
    printf '%s\t%s\n' "$label" "$rc" >>"$out/status.tsv"
    (( rc == 0 ))
}
for dir in kit-deadline kit-signals; do
    cp "$cluster/machines/"{registry,journal}.md "$stage/$dir/"
done
kit_logged kit-deadline "$stage/kit-deadline" call_deadline
kit_logged kit-signals "$stage/kit-signals" signal_probe
cat "$stage/kit-deadline/call_deadline."{pins,notes} >"$out/kit-deadline-pins.log"
# A second compile of the same source must give the same tree and pins.
mkdir "$stage/kit-again"
cp "$stage/kit-deadline/"{registry,journal}.md "$stage/kit-again/"
kit_logged kit-again "$stage/kit-again" call_deadline
cmp "$stage/kit-deadline/call_deadline.json" "$stage/kit-again/call_deadline.json"
cmp "$stage/kit-deadline/call_deadline.pins" "$stage/kit-again/call_deadline.pins"

(cd "$stage/sdk" && run sdk-signals-build nova_build src/signals.nv -o "$stage/signals")
(cd "$stage/sdk" && run sdk-deadline-build nova_build src/deadline.nv -o "$stage/deadline")
sha256sum "$stage/signals" "$stage/deadline" >>"$out/inputs.log"
mkdir "$stage/profile-signals" "$stage/profile-deadline"
run sdk-signals "$stage/signals" "$stage/kit-signals" "$stage/profile-signals"
expect sdk-signals 'PASS host timer: stale_owner old_wait=preserved duplicate=read late=stale_wait' \
    'PASS signals: same=unchanged missing=ignored again=opened check=opened renew=opened call=closed restart=2 orders=1 claims=1'
run sdk-deadline "$stage/deadline" "$stage/kit-deadline" "$stage/profile-deadline"
expect sdk-deadline \
    'PASS deadline first: before=same_state due=Expiring stale_address=stale_wait late=same_state duplicate=read settled=TimedOut closed=stale_wait' \
    'PASS answer first: complete=Done duplicate=read due=stale_wait cancel=stale_wait' \
    'PASS cancel first: cancel=Cancelling late=same_state due=same_state settled=Revoked' \
    'PASS compare and set: winner=Expiring loser=revision_conflict loser=unread stale=stale_wait' \
    'PASS stale owner: prepare=stale_owner status=stale_owner commit=stale_owner address=preserved due=memory' \
    'PASS deadline probe'
# The timer is the test's memory only: the profile keeps no due field, and a
# timer ID appears only inside the event of the entry that consumed it.
[[ $(ls "$stage/profile-deadline" | grep -c '^entry-') == 16 ]]
! grep -q '"due"' "$stage/profile-deadline/"*/record
[[ $(grep -l '"id":"due/4"' "$stage/profile-deadline/"entry-*/record | wc -l) == 1 ]]
cut -c66- "$stage/profile-deadline"/entry-*/record | jq -se '
    [.[] | select(.receipt.instance=="stale-owner")] | length == 2 and
    (.[0].receipt.state=="Running" and .[0].receipt.revision==1 and .[0].receipt.address!="") and
    (.[1].receipt.state=="Expiring" and .[1].receipt.revision==2 and .[1].event.id=="due/4" and
     .[1].event.address==.[0].receipt.address and .[1].observed==100)
' >/dev/null
printf '%s\n' 'PASS profile: entries=16 due_field=absent timer_id=only_in_fired_entry owner_change=address_preserved' \
    >"$out/profile.log"

# Policy level on the same compiled tree: the three upstream orderings.
cp "$cluster/tests/policies/call-deadline-"*.alula.test.json "$stage/policies/"
cp "$cluster/machines/"{registry,journal}.md "$stage/policies/"
cp "$stage/kit-deadline/call_deadline.json" "$stage/policies/call_deadline.alula.json"
run policy-deadline "$ALULA" test "$stage/policies" -v
expect policy-deadline '3 of 3 tests passed'
# A due-1 tick must not expire: the mutated fixture moves the boundary to 99.
mkdir "$stage/policy-mutant"
cp "$stage/policies/"* "$stage/policy-mutant/"
jq -e '(.steps[] | select(.event.name=="expire" and .event.input=="99") | .expect.state) = "Expiring"' \
    "$stage/policies/call-deadline-expire.alula.test.json" >"$stage/policy-mutant/call-deadline-expire.alula.test.json"
rc=0
run policy-mutant "$ALULA" test "$stage/policy-mutant" || rc=$?
[[ $rc == 1 ]]
! has policy-mutant '3 of 3 tests passed'
has policy-mutant '2 of 3 tests passed'
has policy-mutant '  - step 2 (feed): state: expected Expiring, got Running'

# Mutation controls: each relaxed SDK check must break exactly one assertion.
mutate() {
    local name=$1 from=$2 to=$3
    local dir="$stage/$name"
    rm -rf -- "$dir"
    cp -R "$stage/sdk" "$dir"
    grep -Fq -- "$from" "$dir/src/runtime/$5"
    sed -i "s|$from|$to|" "$dir/src/runtime/$5"
    (cd "$dir" && run "$name-build" nova_build "src/$6" -o "$stage/$name")
    rc=0
    run "$name" "$stage/$name" "$stage/kit-deadline" "$stage/profile-$name" || rc=$?
    [[ $rc != 0 ]]
    has "$name" "panic: deadline.nv"
}
# No address comparison: the stale-address signal is no longer refused.
mutate mutant-address 'if address == "" || ev.address != address { return Err("stale_wait") }' \
    'if address == "" { return Err("stale_wait") }' prepare.nv prepare.nv
grep -Eq 'assert failed: problem\(rt.apply\(s, signal\("stale", addr, "complete", KEY\)' "$out/mutant-address.log"
# No closed-owner refusal in commit: the proposal of the old owner is accepted.
mutate mutant-owner 'if plan.epoch != @epoch || @fd < 0 { return Err("stale_owner") }' \
    'if plan.epoch != @epoch { return Err("stale_owner") }' log.nv log.nv
grep -Eq 'assert failed: problem\(next.commit\(stale\)\) == "stale_owner"' "$out/mutant-owner.log"
printf 'PASS local cluster deadline controls (%s)\n' "$out"
