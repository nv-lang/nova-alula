#!/usr/bin/env bash
# Optional candidate-only experiment after proof.sh; takes its evidence directory.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
[[ $# == 1 ]] || { echo "Usage: $0 PROOF_EVIDENCE_DIRECTORY" >&2; exit 2; }
evidence=$(realpath "$1")
out="$evidence/candidate-host"
mkdir "$out"
candidate=1e4104c489567e006ec70653a4002924490734db
contract=sha256:4df6ecacfde444364fb323b18397c6ed63cd0afb0c58ae0f22560c8b55bff2e6
public_artifact=sha256:46ca002571a0e8c72f4ffc8200e0e68c1658cf6eeb4e553b214ddb8204401364
integrated_artifact=sha256:d9cdcc63012e1407fc273e3883714bd436015f0b019c905453cc242fdd50c6a7
candidate_artifact=sha256:2ca00d7856c75c9cf986994876c430d6b14151e3562a14bc3dc0820ac225f9fe
inputs=${CLUSTER_INPUTS:-"$HOME/check037.dex5i1Bn"}
archive="$inputs/cluster-2bf0095a68777678166660e224505ab5501877df.tar"
source "$HOME/.bb-scratch/alula-0.35.2/env.sh"
export GIT_ALLOW_PROTOCOL=file LC_ALL=C

printf '%s\n' "3e8e823ed525721090a87c20ab223aee7ca44af5603caedb33906b13b7dd160e  $archive" | sha256sum -c
mkdir "$out/alula" "$out/cluster"
git -C "$root" archive "$candidate" | tar -xf - -C "$out/alula"
printf 'Alula source %s (git archive, no diff)\n' "$candidate" >"$out/inputs.log"
tar -xf "$archive" -C "$out/cluster"
export ALULA_SRC="$out/alula" ALULA="$out/alula-cli"
(
    cd "$ALULA_SRC"
    nova-heavy-slot --targeted nova build src/alula.nv --toolchain clang -o "$ALULA"
) >"$out/alula-build.log" 2>&1
sha256sum "$ALULA" >>"$out/inputs.log"
cd "$out/cluster"
for name in delivery.alula.md registry.md journal.md; do
    cmp "machines/$name" "$evidence/candidate-1/$name"
    sha256sum "machines/$name" >>"$out/inputs.log"
done
for attempt in 1 2; do
    stage="$out/compile-$attempt"
    mkdir "$stage"
    cp machines/{delivery.alula.md,registry.md,journal.md} "$stage/"
    "$ALULA" compile "$stage/delivery.alula.md" -o "$stage/delivery.alula.json" \
        --manifest "$stage/delivery.manifest" >"$out/delivery-compile-$attempt.log" 2>&1
    grep -Fxq "alula: note: manifest contract $contract" "$out/delivery-compile-$attempt.log"
    grep -Fxq "alula: note: manifest artifact $candidate_artifact" "$out/delivery-compile-$attempt.log"
    cmp "$stage/delivery.alula.json" "$evidence/candidate-1/delivery.alula.json"
done

git init -q
git apply "$here/release-037.patch"
cp src/delivery.nv "$out/delivery-original.nv"
sed -i "s/$public_artifact/$candidate_artifact/" src/delivery.nv
rc=0
diff -u "$out/delivery-original.nv" src/delivery.nv >"$out/delivery.diff" || rc=$?
[[ $rc == 1 ]]
# The exact git archive above supplies host sources. Keep the CLI version
# guard, then use the upstream local staging and build commands.
sed -e '/^release=/d' -e '/^\[\[ \$(git -C /d' \
    -e '/^# Узел кодирует/,$d' build.sh >build-candidate-local.sh
nova-heavy-slot --targeted bash build-candidate-local.sh >"$out/host-build.log" 2>&1

cd target
./cluster check >"$out/check-candidate.log" 2>&1
grep -Fxq 'PASS Delivery: direct, reconciled, replay and invalid histories' "$out/check-candidate.log"
grep -Fxq 'PASS Deadline engine: boundary, before, cancel and late complete, settlement, foreign id, success' "$out/check-candidate.log"
printf 'candidate\t0\n' >"$out/status.tsv"
cmp machines/delivery.pins <(printf '%s\n' "$contract" "$candidate_artifact")
for control in public-artifact integrated-artifact wrong-contract; do
    stage="$out/$control"
    mkdir "$stage"
    cp -R machines "$stage/"
    case $control in
        public-artifact) printf '%s\n' "$contract" "$public_artifact" ;;
        integrated-artifact) printf '%s\n' "$contract" "$integrated_artifact" ;;
        wrong-contract) printf 'sha256:%064d\n%s\n' 0 "$candidate_artifact" ;;
    esac >"$stage/machines/delivery.pins"
    rc=0
    (cd "$stage" && ulimit -c 0 && "$out/cluster/target/cluster" check) >"$out/$control.log" 2>&1 || rc=$?
    printf '%s\t%s\n' "$control" "$rc" >>"$out/status.tsv"
    [[ $rc == 101 ]]
    grep -Fq 'assert failed: delivery_pinned(expected)' "$out/$control.log"
done
printf 'PASS isolated candidate host (%s)\n' "$out"
