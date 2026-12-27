#!/usr/bin/env bash
# Run the Linux CLI release checks on prebuilt binaries and retain every result.
set -euo pipefail

if (( $# != 5 )); then
    echo "usage: $0 ALULA ALULA_035 ALULA_JS FILE_IDENTITY_PROBE LOG_DIRECTORY" >&2
    exit 2
fi
cli=$(realpath -e -- "$1")
old_cli=$(realpath -e -- "$2")
js=$(realpath -e -- "$3")
identity=$(realpath -e -- "$4")
output=$(realpath -e -- "$5")
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
logs=$(mktemp -d -- "$output/alula-linux-release.XXXXXXXX")
{
    printf 'source commit: '
    git rev-parse HEAD
    git status --short
    if [[ -e "$js/.git" ]]; then
        printf 'Alula.js commit: '
        git -C "$js" rev-parse HEAD
        git -C "$js" status --short
    fi
    sha256sum -- "$cli" "$old_cli" "$identity" "$js/src/index.mjs"
} > "$logs/inputs.log"
sha256sum -- nova.lock.toml probes/file_identity/nova.lock.toml \
    probes/service_bridge_probe/nova.lock.toml > "$logs/dependency-locks.sha256"
printf 'step\texit\n' > "$logs/results.tsv"
printf 'logs: %s\n' "$logs"

failed=0
check() {
    local name=$1 rc=0
    shift
    "$@" > "$logs/$name.log" 2>&1 || rc=$?
    printf '%s\t%s\n' "$name" "$rc" >> "$logs/results.tsv"
    if (( rc != 0 )); then
        printf 'FAIL %s (%s) — %s\n' "$name" "$rc" "$logs/$name.log"
        failed=1
    else
        printf 'PASS %s\n' "$name"
    fi
}

check examples "$cli" test examples
check guards sh scripts/guards/run-all.sh --ci
check ordered python3 tools/test_ordered_comparison.py "$cli"
check migration python3 tools/test_migrate_236.py --alula "$cli"
check admission python3 scripts/check-admission-release.py --alula "$cli" --alula-js "$js"
check admission-035 python3 scripts/check-admission-release.py --alula "$cli" --alula-js "$js" --corpus-035 --alula-035 "$old_cli"
check parties bash probes/parties036/proof.sh "$cli"
for probe in process036 supervisor036 files036 poll036 agent036; do
    check "$probe" python3 -I "probes/$probe/proof.py" "$cli"
done
check file-identity python3 -I probes/file_identity/proof.py "$identity"

build_bridge() (
    cd probes/service_bridge_probe || exit
    nova build main.nv -o "$logs/service-bridge"
)

test_live_store() (
    umask 077
    local fixture
    fixture=$(mktemp -d -- "$logs/live-store.XXXXXXXX") || exit
    trap 'rm -f -- "$fixture/key"' EXIT
    head -c 32 /dev/urandom > "$fixture/key" || exit
    export ALULA_STORE_TEST_DIRECTORY="$fixture"
    export ALULA_STORE_TEST_KEY_PATH="$fixture/key"
    ALULA_STORE_TEST_PYTHON=$(realpath -e -- "$(command -v python3)") || exit
    export ALULA_STORE_TEST_PYTHON
    export ALULA_STORE_TEST_BACKEND="$root/tools/service_call_backend.py"
    nova test src/service_calls --jobs 2 --timeout 600 "$@"
)

check service-bridge-build build_bridge
check service-store-tools env ALULA_STORE_TEST_PROBE="$logs/service-bridge" \
    python3 tools/test_service_call_store.py
check service-store-native test_live_store
check service-store-native-strict test_live_store --strict-effects
check dependency-locks sha256sum --check "$logs/dependency-locks.sha256"

exit "$failed"
