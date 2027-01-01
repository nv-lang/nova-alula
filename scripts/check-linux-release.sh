#!/usr/bin/env bash
# Run the Linux release checks and retain every result.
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

check_oracle() {
    local version
    version=$(nova --version) || return
    printf 'Oracle: %s (%s)\n' "$version" "$(command -v nova)"
    if [[ "$version" != "nova $(cat oracle.pin)" ]]; then
        printf 'Expected Oracle %s from oracle.pin\n' "$(cat oracle.pin)" >&2
        return 1
    fi
    oracle_verified=1
}

require_build_prerequisites() {
    if (( ! oracle_verified )); then
        printf 'Pinned Oracle is required; see oracle.log\n' >&2
        return 1
    fi
    if (( ! dependency_pins_verified )); then
        printf 'Verified dependency pins are required; see dependency-pins.log\n' >&2
        return 1
    fi
}

record_dependency_locks() {
    local tracked
    tracked=$(git ls-tree -r --name-only HEAD -- probes) || return
    mapfile -t probe_locks < <(printf '%s\n' "$tracked" | sed -n '/\/nova\.lock\.toml$/p')
    if (( ${#probe_locks[@]} == 0 )); then
        printf 'No tracked probe lockfiles found\n' >&2
        return 1
    fi
    sha256sum -- nova.lock.toml "${probe_locks[@]}" > "$logs/dependency-locks.sha256" || return
    dependency_locks_recorded=1
}

check_dependency_pins() {
    if (( ! dependency_locks_recorded )); then
        printf 'Dependency lock snapshot failed; see dependency-locks-before.log\n' >&2
        return 1
    fi
    python3 -I - "${probe_locks[@]}" <<'PY' || return
import sys
import tomllib
from pathlib import Path


def packages(path):
    with Path(path).open("rb") as lock:
        return {pkg["name"]: pkg for pkg in tomllib.load(lock)["package"]}


fields = ("source", "git", "commit")
release = packages("nova.lock.toml")
failed = False
for path in sys.argv[1:]:
    try:
        probe = packages(path)
    except (OSError, ValueError, KeyError) as error:
        print(f"FAIL {path}: {error}")
        failed = True
        continue
    matches = True
    for name, package in release.items():
        expected = tuple(package[field] for field in fields)
        candidate = probe.get(name, {})
        actual = tuple(candidate.get(field) for field in fields)
        if actual != expected:
            print(f"FAIL {path}: {name} {fields}: {actual!r}, expected {expected!r}")
            matches = False
            failed = True
        # Transitive git entries may omit the registry version.
        if "version" in package and "version" in candidate and candidate["version"] != package["version"]:
            print(f"FAIL {path}: {name} version {candidate['version']!r}, expected {package['version']!r}")
            matches = False
            failed = True
    if matches:
        print(f"PASS {path}: {', '.join(release)} pins match nova.lock.toml")
sys.exit(failed)
PY
    dependency_pins_verified=1
}

probe_locks=()
oracle_verified=0
dependency_locks_recorded=0
dependency_pins_verified=0
check oracle check_oracle
check dependency-locks-before record_dependency_locks
check dependency-pins check_dependency_pins

check examples "$cli" test examples
check release-pins "$cli" test examples/pins
review_issuance() {
    require_build_prerequisites || return
    bash probes/pilot040/issuance/run.sh "$cli"
}
check review-issuance review_issuance
check review-turn python3 -IB probes/pilot040/review_turn.py "$cli"
check coordinator-freeze python3 -IB probes/pilot040/freeze.py "$cli"
check child-transport python3 -IB probes/child_lifecycle/transport_test.py
check child-managed python3 -IB probes/child_lifecycle/managed_test.py
check child-work python3 -IB probes/child_lifecycle/work.py "$cli"
check guards sh scripts/guards/run-all.sh --ci
check ordered python3 tools/test_ordered_comparison.py "$cli"
check migration python3 tools/test_migrate_238.py --alula "$cli"
check admission python3 scripts/check-admission-release.py --alula "$cli" --alula-js "$js"
check admission-035 python3 scripts/check-admission-release.py --alula "$cli" --alula-js "$js" --corpus-035 --alula-035 "$old_cli"
check parties bash probes/parties036/proof.sh "$cli"
for probe in process036 supervisor036 files036 poll036 agent036; do
    check "$probe" python3 -I "probes/$probe/proof.py" "$cli"
done
check process-named python3 -I probes/process039/proof.py "$cli"
check process-index python3 -I probes/process039/index_control.py "$cli"
check process-copy python3 -I probes/process039/copy_control.py "$cli"
check process-plan-input python3 -I probes/process039/plan_control.py "$cli"
check process-plan-refusals "$cli" test probes/check_plan
check process-plan python3 -I probes/check_plan/proof.py "$cli"
check agent-manifest python3 -I probes/agent039/proof.py "$cli"
check transition-coverage python3 -I probes/coverage/proof.py "$cli"
check migration-receipt python3 -I probes/migration197/proof.py "$cli"
check migration-journal python3 -I probes/migration197/journal.py "$cli"
check inspect python3 -I probes/inspect/proof.py "$cli"
check explain python3 -I probes/explain/proof.py "$cli"
check compare-history env ALULA_CLI="$cli" python3 -I tools/test_alula_compare.py
check compare-native env ALULA_CLI="$cli" ALULA_NATIVE_COMPARE=1 python3 -I tools/test_alula_compare.py -k test_real_
check verify-native python3 -I tools/test_alula_verify.py "$cli" --native
check verify-progress python3 -I probes/native_analysis/progress.py --native "$cli"
check analysis-native python3 -I probes/native_analysis/proof.py --native "$cli"
check verify-scenarios python3 -I tools/test_alula_verify.py "$cli"
check invariants python3 -I probes/invariants/proof.py "$cli"
check authority env ALULA_CLI="$cli" python3 -I tools/test_alula_authority.py
check authority-native env ALULA_CLI="$cli" ALULA_NATIVE_AUTHORITY=1 python3 -I tools/test_alula_authority.py -k test_real_
check journal-lineage python3 -I probes/explain/journal_proof.py "$cli"
check explain-history env ALULA_CLI="$cli" python3 -I probes/explain/test_lookup.py
check explain-history-native python3 -I probes/explain/history_native.py "$cli"
check typed-operations python3 -I probes/typed039/proof.py "$cli"
check batch-recovery-cli python3 -I probes/recover039/proof.py "$cli"
check recovery-trace python3 -I tools/test_recovery_trace.py
check fault-record python3 -EsB tools/fault_matrix.py record --cli "$cli" --out "$logs/matrix.json"
check fault-check "$cli" test --faults "$logs/matrix.json"
check fault-replay python3 -EsB tools/fault_matrix.py replay "$logs/matrix.json" --cli "$cli"
check fault-mutate python3 -EsB tools/fault_matrix.py mutate "$logs/matrix.json" --checker "'$cli' test --faults"
check timer-recovery python3 -I probes/deadline/proof.py "$cli"
check timer-ack python3 -I probes/deadline/ack.py "$cli"
check timer-scheduler python3 -I tools/test_watch_timers.py
check timer-discovery python3 -I probes/timer_supervisor/proof.py "$cli"
check file-identity python3 -I probes/file_identity/proof.py "$identity"

check service037-tests "$cli" test probes/service037
check service037 python3 -I probes/service037/proof.py "$cli"
# The HTTPS fixture imports the adjacent service proof.
check service037-faults python3 -EsB probes/service037/faults.py "$cli"
check service037-crash python3 -EsB probes/service037/crash.py "$cli"
check service037-https python3 -EsB probes/service037/https_test.py "$cli"

build_probe() (
    require_build_prerequisites || exit
    cd "probes/$1" || exit
    nova build main.nv --toolchain clang --timeout 600 -o "$logs/$2"
)

run_proof() {
    local probe=$1
    if [[ ! -x "$logs/$probe" ]]; then
        printf 'Missing executable %s; see %s-build.log\n' "$logs/$probe" "$probe" >&2
        return 1
    fi
    bash "probes/${probe}_probe/proof.sh" "$logs/$probe"
}

check review-build build_probe rollout_review review
check review-proof python3 -I probes/rollout_review/proof.py "$logs/review" "$cli"
check rollout-build build_probe rollout rollout
check rollout-precommit python3 -I probes/rollout/precommit.py "$logs/rollout"
check rollout-assignment python3 -I probes/rollout/proof.py "$logs/rollout"
check rollout-process python3 -I probes/rollout/process.py "$logs/rollout" "$cli"
check batch-build build_probe batch_recovery batch
check batch-recovery python3 -I probes/batch_recovery/proof.py "$logs/batch"
check batch-review python3 -I probes/batch_recovery/review.py "$logs/batch"

for probe in lock admit engine executor http; do
    check "$probe-build" build_probe "${probe}_probe" "$probe"
    check "$probe-proof" run_proof "$probe"
done

test_service_module() {
    require_build_prerequisites || return
    nova test "src/$1" --jobs 2 --timeout 600 --strict-effects
}

check rollout-sdk test_service_module rollout

run_https_proof() {
    if [[ ! -x "$logs/https" ]]; then
        printf 'Missing executable %s; see https-build.log\n' "$logs/https" >&2
        return 1
    fi
    python3 -I probes/https_probe/proof.py "$logs/https"
}

run_openapi_proof() {
    require_build_prerequisites || return
    # The release checker runs under the target slot acquired by its caller.
    bash probes/openapi037/proof.sh --inside-nova-slot
}

check service-adapters-native test_service_module service_adapters
check service-https-native test_service_module service_https
check https-build build_probe https_probe https
check https-proof run_https_proof
check openapi037 run_openapi_proof

test_live_store() (
    require_build_prerequisites || exit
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

check service-bridge-build build_probe service_bridge_probe service-bridge
check service-store-tools env ALULA_STORE_TEST_PROBE="$logs/service-bridge" \
    python3 tools/test_service_call_store.py
check service-store-native test_live_store
check service-store-native-strict test_live_store --strict-effects
check dependency-locks sha256sum --check "$logs/dependency-locks.sha256"

exit "$failed"
