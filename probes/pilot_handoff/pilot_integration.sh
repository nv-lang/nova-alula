#!/usr/bin/env bash
# Run only against the isolated Pilot fixture with its bb double.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
source_dir=$(realpath "${1:?frozen Pilot fixture}")
export ALULA_HANDOFF_PROBE
ALULA_HANDOFF_PROBE=$(realpath "${2:?probe binary}")
test_dir=$(mktemp -d)
trap 'rm -rf -- "$test_dir"' EXIT
cp -a "$source_dir" "$test_dir/app"
python3 "$here/install_candidate.py" "$test_dir/app"
export GIT_AUTHOR_NAME='Pilot Test' GIT_COMMITTER_NAME='Pilot Test'
export GIT_AUTHOR_EMAIL='pilot-test@example.invalid' GIT_COMMITTER_EMAIL='pilot-test@example.invalid'
bash "$test_dir/app/tests/handoff.sh" "$test_dir/check" "$test_dir/app/target/pilot"
cd "$test_dir/check"
session=$(cat thr_test.series)
previous=$(head -1 requests)
key=$(basename "$previous")
grep -q 'done .* lost no-reply' "$session"/alula-delivery/*.journal
grep -q 'done .* applied sent' "$session"/alula-delivery/*.journal
# Call the Alula gate directly, past Pilot's local reservation check.
rc=0
"$ALULA_HANDOFF_PROBE" deliver "$session" "$key" thr_test "$PWD/bb" || rc=$?
test "$rc" = 3
test "$(wc -l < requests)" = 2
cmp delivered "$session/send-$key/intent/body"
echo "PASS Pilot and direct Alula replay after lost reply; one Next reached bb"
