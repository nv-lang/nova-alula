#!/usr/bin/env bash
# Linux, from the Alula root with the pinned SDK and NOVA_HOME loaded.
# Build a temporary in-module driver. No connection to the user's BB.
set -euo pipefail
umask 077
D=$(mktemp -d /tmp/alula-review.XXXXXXXX)
trap 'rm -rf -- "$D"' EXIT
cp -R src nova.toml nova.lock.toml "$D/"
cp probes/pilot040/issuance/attempt_review*.nv "$D/src/standard_executor/"
cp probes/pilot040/issuance/review_observation.nv "$D/src/process_runner/"
cp --parents tools/service_call_{backend,store,protection}.py probes/check_plan/{check_plan.alula.md,registry.md} "$D/"
cp probes/pilot040/issuance/{proof.py,bb-double} "$D/"
cp probes/pilot040/issuance/checkattempt.nv "$D/src/"
cp probes/pilot040/issuance/attempt_probe.nv "$D/src/standard_executor/"
args=()
if (( $# > 0 )); then
    args=("$(realpath -e -- "$1")")
    cp probes/pilot040/{review-turn.alula.md,review-registry.md,owner_fixture.py} "$D/"
    cp probes/pilot040/issuance/compare_turn.py "$D/"
fi
cd "$D"
NOVA_MULTI_TU_JOBS=2 nova build --strict-effects --toolchain clang src/checkattempt.nv -o attempt >atb.log 2>&1 || { tail -15 atb.log; exit 1; }
python3 -IB proof.py "${args[@]}"
