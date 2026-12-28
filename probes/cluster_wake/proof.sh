#!/usr/bin/env bash
# Run from any directory. The sole argument is a new evidence directory
# outside the checkout. Nothing is started except short-lived test processes.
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
release=8ad4c72a7f687ff20f3e2cd907c7323e3bee72b1
export ALULA_SRC=$(realpath "$inputs/alula")
export ALULA=$(realpath "$inputs/cli")
unset ALULA_034_PROFILE
source "$HOME/.bb-scratch/alula-0.35.2/env.sh"
export PATH="$HOME/.local/bin:$PATH"
export GIT_ALLOW_PROTOCOL=file
export LC_ALL=C
ulimit -c 0

run() {
    local label=$1 limit=$2 rc=0
    shift 2
    printf '%s cwd=%q timeout=%s' "$label" "$PWD" "$limit" >>"$out/commands.log"
    printf ' %q' "$@" >>"$out/commands.log"
    printf '\n' >>"$out/commands.log"
    timeout --kill-after=5 "$limit" "$@" >"$out/$label.log" 2>&1 || rc=$?
    printf '%s\t%s\n' "$label" "$rc" >>"$out/status.tsv"
    if (( rc != 0 )); then
        tail -n 40 "$out/$label.log" >&2
        return "$rc"
    fi
}

cd "$root"
printf '%s\n' "ab49b33e70791a08558dfe4d4d7339cce25763a0c4bc0cc678005910b9a5b9de  $archive" | sha256sum -c
printf '%s\n' "a9663167eb46efaeb51f1fcfe9c5d99b52ccf53e93040676a71809e6b1e35892  $ALULA" | sha256sum -c
[[ $(git -C "$ALULA_SRC" rev-parse HEAD) == "$release" ]]
[[ -z $(git -C "$ALULA_SRC" status --porcelain --untracked-files=all -- src libs examples spec tools nova.toml) ]]
{
    git rev-parse HEAD
    git -C "$ALULA_SRC" rev-parse HEAD
    nova --version
    "$ALULA" --version
    sha256sum "$archive" "$ALULA" "$inputs/probe.patch" "$here/proof.sh" \
        "$here/wake.nv" "$here/host.py"
} >"$out/inputs.log"

# Disposable copy of Cluster 0fa28af64 with the 0.37 probe patch. The wake
# host and nothing else is added to its SDK sources.
mkdir "$out/cluster"
cluster="$out/cluster"
tar -xf "$archive" -C "$cluster"
(
    cd "$cluster"
    git init -q
    git apply --exclude=src/delivery.nv "$inputs/probe.patch"
)
grep -Fxq "commit = \"$release\"" "$cluster/sdk/nova.lock.toml"
stage="$out/stage"
mkdir -p "$stage"/{sdk/src,kit}
cp "$cluster/sdk/"{nova.toml,nova.lock.toml} "$stage/sdk/"
cp -R "$cluster/sdk/src/"{runtime,mail} "$stage/sdk/src/"
cp "$cluster/tests/runtime/held.nv" "$stage/sdk/src/runtime/"
cp "$here/wake.nv" "$stage/sdk/src/"
diff -rq "$cluster/sdk/src/runtime" "$stage/sdk/src/runtime" | grep -v held.nv && exit 1 || true
cp "$cluster/machines/"{registry,journal}.md "$stage/kit/"
"$ALULA" compile "$cluster/machines/call_deadline.alula.md" -o "$stage/kit/call_deadline.json" \
    --manifest "$stage/kit/call_deadline.manifest" --force 2>"$stage/kit/notes" || { cat "$stage/kit/notes"; exit 1; }
sed -n 's/^alula: note: manifest \(contract\|artifact\) \(sha256:.*\)$/\2/p' "$stage/kit/notes" >"$stage/kit/call_deadline.pins"
[[ $(wc -l <"$stage/kit/call_deadline.pins") == 2 ]]
jq -e '.alula_version == "0.37" and .machine == "CallDeadline"' "$stage/kit/call_deadline.json" >/dev/null
cat "$stage/kit/"{call_deadline.pins,notes} >"$out/kit.log"
if [[ -n ${OWN_KIT:-} ]]; then
    # An independently built kit must give the same tree and pins.
    cmp "$OWN_KIT/call_deadline.json" "$stage/kit/call_deadline.json"
    cmp "$OWN_KIT/call_deadline.pins" "$stage/kit/call_deadline.pins"
    echo "own-kit tree and pins identical" >"$out/own-kit.log"
fi

(cd "$stage/sdk" && run host-build 900 nova-heavy-slot --targeted nova build --toolchain clang src/wake.nv -o "$stage/wake-host")
sha256sum "$stage/wake-host" >>"$out/inputs.log"
for plan in expire answer cancel; do
    run "case-$plan" 300 python3 -I "$here/host.py" "$stage/wake-host" "$stage/kit" "$out/case-$plan" "$plan"
    grep -q "^PASS SIGKILL before due: plan=$plan " "$out/case-$plan.log"
    grep -q "^PASS wake host: plan=$plan " "$out/case-$plan.log"
    grep -q "^PASS audit host: plan=$plan " "$out/case-$plan.log"
    grep -q "^PASS case $plan: " "$out/case-$plan.log"
done
grep -h '^PASS' "$out"/case-{expire,answer,cancel}.log >"$out/pass.log"

# Negative control: without the SDK early guard the test host must refuse to pass.
mutant="$stage/sdk-mutant"
mkdir "$mutant" "$out/mutant"
cp -R "$stage/sdk/." "$mutant/"
python3 -I - "$mutant/src/runtime/timer.nv" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
text = path.read_text()
old = 'if observed < t.unix_ms { return Err("not_due") }'
if text.count(old) != 1:
    raise SystemExit("expected one early guard")
path.write_text(text.replace(old, 'if false { return Err("not_due") }'))
PY
(cd "$mutant" && run mutant-build 900 nova-heavy-slot --targeted nova build --toolchain clang src/wake.nv -o "$stage/wake-mutant")
rc=0
run mutant 300 python3 -I "$here/host.py" "$stage/wake-mutant" "$stage/kit" "$out/mutant/case-expire" expire || rc=$?
[[ $rc != 0 ]]
grep -Fq 'assert failed: problem(rt.apply(s, t.event(), clock())) == "not_due"' "$out/mutant/case-expire/arm.log"
[[ ! -e "$out/mutant/case-expire/mark" ]]
printf '%s\n' 'PASS negative control: no early guard, arm refuses before the marker' >"$out/negative.log"
cat "$out/negative.log" "$out/pass.log"
echo "PASS local cluster automatic wake ($out)"
