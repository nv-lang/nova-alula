#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/release-evidence.sh"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
root=$tmp/repo
logs=$tmp/logs
js=$tmp/js
mkdir -p "$logs" "$js/src" "$tmp/bin"
git init -q "$root"
echo pin > "$root/oracle.pin"
git -C "$root" add oracle.pin
git -C "$root" -c user.email=test@example.org -c user.name=test commit -qm base
cli=$tmp/cli
identity=$tmp/identity
old_cli=$tmp/old
touch "$cli" "$old_cli" "$identity" "$js/src/index.mjs"
ln -s /bin/true "$tmp/bin/nova"
export PATH="$tmp/bin:$PATH"
release_inputs > "$logs/inputs.log"
failed=0
check examples echo '117 of 117 tests passed'
[[ $failed == 0 ]]
refuse() {
    failed=0
    check "$@" > /dev/null
    [[ $failed == 1 ]]
}
refuse release-pins true
refuse service037-tests echo '0 of 0 tests passed'
refuse process-plan-refusals echo '2 of 2 tests passed'
refuse review-turn echo 'PASS incomplete'
refuse service-store-native echo 'PASS: 0  FAIL: 0'
refuse service-adapters-native printf 'PASS one\nPASS: 2  FAIL: 0\n'
refuse service-https-native printf 'PASS one\nPASS: 1  FAIL: 1\n'
refuse change bash -c 'echo changed >> "$1"' _ "$cli"
refuse stale touch "$tmp/unexpected"
[[ ! -e "$tmp/unexpected" ]]
: > "$cli"
echo changed >> "$root/oracle.pin"
refuse dirty touch "$tmp/unexpected"
[[ ! -e "$tmp/unexpected" ]]
git -C "$root" restore oracle.pin
sha256sum --quiet --strict --check "$logs/steps.sha256"
echo changed >> "$logs/examples.log"
if sha256sum --status --check "$logs/steps.sha256"; then exit 1; fi
echo 'PASS release evidence'

printf 'a\nb\n' > "$tmp/plan"
for rows in 'a 0' 'b 0 a 0' 'a 0 a 0' 'a 0 b 1' 'a 0 b 0 c 0' 'a 0 b 0'; do
    { printf 'step\texit\n'; printf '%s\t%s\n' $rows; } > "$tmp/results"
    if release_complete "$tmp/results" "$tmp/plan"; then
        [[ "$rows" == 'a 0 b 0' ]]
    else
        [[ "$rows" != 'a 0 b 0' ]]
    fi
done
