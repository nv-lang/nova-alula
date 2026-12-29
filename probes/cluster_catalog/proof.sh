#!/usr/bin/env bash
# Run from any directory. The sole argument is a new evidence directory
# outside the checkout. Only the disposable coordinator is rebuilt. The supplied Cluster target is
# copied, hashed and run in a disposable network namespace as the calling user.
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
archive="$inputs/cluster-6d7ae999b3f6720f8d6056f54cdb0eb33a3518c0.tar"
built="$inputs/directory/target"
source "$HOME/.bb-scratch/alula-0.35.2/env.sh"
export PATH="$HOME/.local/bin:$PATH"
export LC_ALL=C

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
printf '%s\n' "a78e8e9ea89e40f578e87788ebbe746e6f08ee480a37bccf6bc3abf49b3529de  $archive" | sha256sum -c
[[ -x $built/cluster && -x $built/node && -d $built/machines ]]
{
    git rev-parse HEAD
    git -C "$root" status --porcelain -- probes/cluster_catalog
    nova --version
    sha256sum "$archive" "$built/cluster" "$built/node" "$here/proof.sh" "$here/leader.sh"
    sha256sum "$built/machines/"* | sort -k2
} >"$out/inputs.log"

# Disposable copy of the supplied binaries with their machine kit; the host
# reads machines/*.pins relative to its working directory.
mkdir "$out/target"
cp "$built/cluster" "$built/node" "$out/target/"
cp -R "$built/machines" "$out/target/machines"
(cd "$out/target" && sha256sum cluster node machines/* >"$out/target.sha256")
diff <(cd "$built" && sha256sum cluster node machines/*) "$out/target.sha256"

# Only the disposable coordinator gets the stop point.
stage="$out/build"
mkdir "$stage"
cp -R "$built/source.zd9haO"/{src,libs,examples,spec,tools,nova.toml,nova.lock.toml} "$stage/"
git -C "$stage" init -q
git -C "$stage" add -f .
python3 "$here/barrier.py" "$stage"
git -C "$stage" diff > "$out/barrier.patch"
(cd "$stage" && run barrier-build 900 nova-heavy-slot --targeted nova build --toolchain clang src/cluster_host.nv -o "$out/target/coordinator")
sha256sum "$out/target/coordinator" >> "$out/inputs.log"

# Only loopback exists in the new namespace. Root brings it up and drops to
# the calling user before the scenario starts.
sudo -n unshare -n bash -c '
  ip link set lo up &&
  exec setpriv --reuid="$1" --regid="$2" --init-groups --no-new-privs \
    env -i PATH=/usr/bin:/bin LC_ALL=C bash "$3" "$4"
' _ "$(id -u)" "$(id -g)" "$here/leader.sh" "$out" 2>&1 | tee "$out/leader.log"

grep -q '^PASS local cluster parallel catalog ' "$out/leader.log"
grep -h '^PASS' "$out/pass.log" | tee "$out/summary.log"
echo "PASS local cluster parallel catalog ($out)"
