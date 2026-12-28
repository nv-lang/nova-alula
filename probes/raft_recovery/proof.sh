#!/usr/bin/env bash
# Run from any directory. The sole argument is a new evidence directory
# outside the checkout. It receives a disposable copy of Cluster 0fa28af64.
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
archive="$inputs/cluster-0fa28af64bdef701d64c93a3bdd0433b2547fa87.tar"
source "$HOME/.bb-scratch/alula-0.35.2/env.sh"
export PATH="$HOME/.local/bin:$PATH"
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
printf '%s\n' "ab49b33e70791a08558dfe4d4d7339cce25763a0c4bc0cc678005910b9a5b9de  $archive" | sha256sum -c
{
    git rev-parse HEAD
    nova --version
    sha256sum "$archive" "$here/raft_recovery.py" "$here/recovery.nv" "$here/proof.sh"
} >"$out/inputs.log"

cluster="$out/cluster"
mkdir "$cluster"
tar -xf "$archive" -C "$cluster"
# The archive checksum above is the only identity of the copy. It is used as
# extracted, with no patch; only target/ is added by the builds.
cd "$cluster"
mkdir target

# Upstream tests/raft.sh as the baseline: the same build and the same checks.
for name in replica lab; do
    (cd raft && run "$name-build" nova_build "$PWD/src/$name.nv" -o "$cluster/target/$name")
done
sha256sum target/replica target/lab >>"$out/inputs.log"
mkdir -p "$out/baseline-disk"/{A,B,C}
run baseline-lab target/lab "$out/baseline-disk"
expect baseline-lab \
    'PASS 277 positions, 34 compactions, lagging follower and old snapshot refused' \
    'PASS isolated minority, higher term, split vote and new election' \
    'PASS lost response, one applied result, duplicate, conflict and stale CAS after replay' \
    'PASS 3 replicas: minority lost, majority retained, new term barrier, delayed RPC, committed prefix'
touch "$out/baseline-disk/A/.journal.novatmp"
run baseline-read-1 target/replica "$out/baseline-disk/A" A read
grep -q '^v3' "$out/baseline-read-1.log"
[[ ! -e "$out/baseline-disk/A/.journal.novatmp" ]]
run baseline-read-2 target/replica "$out/baseline-disk/A" B read
has baseline-read-2 'halt'
cp "$out/baseline-disk/A/journal" "$out/baseline-disk/A/.journal.novatmp"
sed -i s/accepted/rejected/ "$out/baseline-disk/A/journal"
run baseline-read-3 target/replica "$out/baseline-disk/A" A read
has baseline-read-3 'halt'
[[ -e "$out/baseline-disk/A/.journal.novatmp" ]]
# replica.nv reaches the disk through journal.nv and ballot.nv only. None of the
# three opens a socket; timers, links and the mesh live in the node binary.
grep -Fxq 'import raft.journal.{initialize, restore, decode, encode, ballot, append, observe_term}' raft/src/replica.nv
grep -Eq '^import std\.os\.\{Os, args\}$' raft/src/replica.nv
! grep -Eqi 'udp|tcp|socket|std\.net|listen' raft/src/replica.nv raft/src/journal.nv raft/src/ballot.nv
! grep -rqi deadline raft/src
printf 'PASS static: replica imports only journal and ballot; no socket, timer or deadline in that closure\n' >"$out/static.log"
printf 'static\t0\n' >>"$out/status.tsv"
cd "$root"

# The replay oracle is built from a second copy of the package with one added file.
mkdir -p "$out/oracle"
cp -R "$cluster/raft" "$out/oracle/raft"
rm -rf "$out/oracle/raft/target"
cp "$here/recovery.nv" "$out/oracle/raft/src/"
(cd "$out/oracle/raft" && run oracle-build nova_build "$PWD/src/recovery.nv" -o "$out/oracle/recovery")
sha256sum "$out/oracle/recovery" >>"$out/inputs.log"

# Independent scenario on its own disposable disk. One process per RPC.
run recovery python3 -I "$here/raft_recovery.py" "$cluster/target/replica" "$out/oracle/recovery" "$out/raft-disk"
expect recovery \
    'PASS init: three fresh journals on a new disk, second init refused' \
    'PASS term 1: A elected, call-1 committed by A and B, C caught up, call-2 only on A' \
    'PASS leadership change: C elected in term 2 without A, stale leader image and forged commit refused' \
    'PASS healing: A replaces the unconfirmed term-1 entry and keeps the committed one; replays agree' \
    'PASS replay after change: repeated call-1 is its original receipt, changed input conflicts, call-3 applied once' \
    'PASS committed prefix: a same-term image over committed entries is refused on A, B, C' \
    'PASS CallDeadline limit: an expire command through Raft is fenced at revision 0 on A, B, C; no deadline method' \
    'PASS local raft recovery: 93 process RPCs, 16 independent replays agree with Nova'
[[ $(ls "$out/raft-disk/_oracle" | wc -l) == 16 ]]

# Mutation control: without the committed-index guard a leader image rewrites
# committed entries. The scenario must stop exactly at that assertion.
mkdir -p "$out/mutant"
cp -R "$cluster/raft" "$out/mutant/raft"
rm -rf "$out/mutant/raft/target"
python3 - "$out/mutant/raft/src/journal.nv" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
old = "if boundary+i < local.committed || entry_term(existing[i]) == entry_term(source[i]) {"
new = "if entry_term(existing[i]) == entry_term(source[i]) {"
text = path.read_text()
if text.count(old) != 1:
    raise SystemExit("expected one matching condition")
path.write_text(text.replace(old, new))
PY
(cd "$out/mutant/raft" && run mutant-build nova_build "$PWD/src/replica.nv" -o "$out/mutant/replica")
rc=0
run mutant python3 -I "$here/raft_recovery.py" "$out/mutant/replica" "$out/oracle/recovery" "$out/mutant-disk" || rc=$?
[[ $rc == 1 ]]
has mutant 'PASS replay after change: repeated call-1 is its original receipt, changed input conflicts, call-3 applied once'
has mutant 'FAIL bogus prefix refused'
! has mutant 'PASS committed prefix: a same-term image over committed entries is refused on A, B, C'
echo "PASS local raft recovery baseline ($out)"
