#!/usr/bin/env bash
# Linux, unprivileged user in a separate loopback-only network namespace.
set -euo pipefail
umask 077
[[ $# == 3 ]] || exit 2
[[ $(/usr/sbin/ip -o link show | cut -d: -f2 | tr -d ' ') == lo && $(id -u) != 0 ]] || exit 2
archive=$(realpath "$1")
built=$(realpath "$2")
mkdir -- "$3"
cd "$3"
export HOME=$PWD TMPDIR=$PWD
printf '%s  %s\n' e132ee4c63e1b7c1d3dc281120ac585d2afbb4fb473a68b7f27ce111c200e2f2 "$archive" | sha256sum -c
tar xf "$archive" tests/live.sh
mkdir target
cp "$built"/{cluster,node} target/
cp -R "$built/machines" target/
sha256sum target/{cluster,node} > binaries.sha256
# Reuse upstream init, election, stop (SIGKILL), and cleanup in each fresh group.
sed '/^if \[\[ .* == --inbox \]\]; then source tests\/inbox.sh/,$d' tests/live.sh >tests/automatic.sh
grep -q '^echo "PASS leader ' tests/automatic.sh
! grep -q '^if .*source tests/inbox.sh' tests/automatic.sh || exit 1
cat >>tests/automatic.sh <<'BODY'
cd target
prefix=("$PWD/cluster" raft-parallel "$group" "$base")
out="$PWD/../$CASE"
mkdir "$out"
due=$(($(date +%s%3N) + 6000))
PARALLEL_DEADLINE=$due "${prefix[@]}" open - - 0 >"$out/open"
jq -e '.ok == true' "$out/open" >/dev/null
unset PARALLEL_DEADLINE
spawn_watch() {
    "${prefix[@]}" watch - - 0 >"$out/$1" &
    pid[$1]=$!
}
collect() {
    wait "${pid[$1]}"
    unset 'pid[$1]'
}
elect() {
    old=$leader
    others=()
    for id in A B C; do [[ $id == "$old" ]] || others+=("$id"); done
    stop "$old"
    find_leader "${others[@]}"
    [[ $old != "$leader" ]]
    echo "elected $leader after $old"
    start "$old"
}
spawn_watch first
if [[ $CASE != drop ]]; then spawn_watch second; fi
sleep .4
kill -0 "${pid[first]}"
[[ $(date +%s%3N) -lt $due ]]
if [[ $CASE == drop ]]; then
    stop first
    elect
    "${prefix[@]}" watch - - 0 drop >"$out/drop"
    jq -e '.error.code == "outcome_unknown"' "$out/drop" >/dev/null
    spawn_watch first
    spawn_watch second
elif [[ $CASE == race ]]; then
    kill -0 "${pid[second]}"
    elect
    [[ $(date +%s%3N) -lt $due ]]
else
    kill -0 "${pid[second]}"
    "${prefix[@]}" cancel - - 0 >"$out/cancel"
    jq -e '.reason == "cancel"' "$out/cancel" >/dev/null
    [[ $(date +%s%3N) -lt $due ]]
fi
collect first
collect second
if [[ $CASE == cancel ]]; then
    for name in first second; do jq -e '.error.code == "job_closed"' "$out/$name" >/dev/null; done
else
    cmp "$out/first" "$out/second"
    jq -e --argjson due "$due" '.state=="stopping" and .reason=="expire" and .observed >= $due' "$out/first" >/dev/null
    echo "due=$due observed=$(jq .observed "$out/first")"
fi
[[ $(call view "$leader" current) == state\|2\|* ]]
for id in A B C; do stop "$id"; done
for id in A B C; do start "$id"; done
find_leader A B C
"${prefix[@]}" watch - - 0 >"$out/replay"
cmp "$out/first" "$out/replay"
if [[ $CASE == cancel ]]; then
    "${prefix[@]}" cancel - - 0 >"$out/cancel-replay"
    cmp "$out/cancel" "$out/cancel-replay"
fi
[[ $(call view "$leader" current) == state\|2\|* ]]
echo "PASS $CASE: two watchers, restart, revision 2"
BODY
for name in drop race cancel; do
    CASE=$name timeout -k 5 60 bash tests/automatic.sh --skip-build >"$name.log" 2>&1
    grep "^PASS $name:" "$name.log"
done
