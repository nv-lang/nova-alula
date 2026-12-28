#!/usr/bin/env bash
# Execute inside a disposable Linux network namespace with only loopback up.
# Every Cluster call runs under a timeout; nodes are killed by PID on exit.
set -euo pipefail
umask 077
ulimit -c 0
[[ $# == 1 ]] || { echo "usage: $0 EVIDENCE_DIRECTORY" >&2; exit 2; }
[[ $(/usr/sbin/ip -o link show | cut -d: -f2 | tr -d ' ') == lo && $(/usr/sbin/ip -o link show lo | grep -c 'LOWER_UP') == 1 ]] ||
    { echo "need isolated network namespace with loopback up" >&2; exit 2; }
[[ $(id -u) != 0 ]] || { echo "need dropped privileges" >&2; exit 2; }
out=$(realpath "$1")
export HOME="$out" TMPDIR="$out" LC_ALL=C
cd "$out/target"
mkdir "$out/run"
logs=$out/logs
mkdir "$logs"
declare -A pid leader
cleanup() {
    local p
    if [[ -n ${coordinator:-} ]]; then
        kill -KILL "$coordinator" 2>/dev/null || true
        wait "$coordinator" 2>/dev/null || true
    fi
    for p in "${pid[@]}"; do kill -KILL "$p" 2>/dev/null || true; done
    for p in "${pid[@]}"; do wait "$p" 2>/dev/null || true; done
    for w in ${watches[@]+"${watches[@]}"}; do kill -KILL "${w#*=}" 2>/dev/null || true; done
}
trap cleanup EXIT

CATALOG=catalog CBASE=22000
FIRST=first FBASE=22110
SECOND=second SBASE=22210
THIRD=third TBASE=22310
CALL=60
members=(A B C)

sha() { printf %s "$1" | sha256sum | cut -c1-64; }
uid_() { date +%s%N; }                                         # unique label; counters die in subshells
b64d() {   # the register stores Base64 without padding
    python3 -I -c 'import base64, sys; s = sys.stdin.read(); sys.stdout.buffer.write(base64.b64decode(s + "=" * (-len(s) % 4)))'
}
slot() { sha "parallel-directory/1/$CATALOG/$1"; }
body_of() { head -c -1 "$1"; }                       # CLI adds one LF, the register stores the bare JSON
opening_of() { body_of "$1" | sha256sum | cut -c1-64; }

log() { printf '%s\n' "$*" >>"$out/progress.log"; echo "$*"; }
fail() { echo "FAIL $*" | tee -a "$out/progress.log" >&2; exit 1; }
# call <label> <limit seconds> <cmd...>: logged command, output to run/<label>.out
call() {
    local label=$1 limit=$2 rc=0
    shift 2
    printf '%s\ttimeout=%s\t' "$label" "$limit" >>"$out/commands.log"
    printf '%q ' "$@" >>"$out/commands.log"
    printf '\n' >>"$out/commands.log"
    timeout --kill-after=5 "$limit" "$@" >"$out/run/$label.out" 2>"$out/run/$label.err" || rc=$?
    printf '%s\t%s\n' "$label" "$rc" >>"$out/status.tsv"
    (( rc == 0 )) || fail "$label exit $rc: $(tail -c 300 "$out/run/$label.out" "$out/run/$label.err" | tr '\n' ' ')"
    return 0
}
ask() {   # ask <group> <base> <id> <key> -> view reply
    local n
    n=$(uid_)
    call "ask-$n" 30 ./node view "$1" "$2" "$3" "$4"
    cat "$out/run/ask-$n.out"
}

start() {   # start <group> <base> <id>
    NOVA_MAXPROCS=1 ./node serve "$1" "$2" "$3" "$out/data" "$out/data" >>"$logs/$1-$3.log" 2>&1 &
    pid[$1-$3]=$!
}
stop() {    # stop <group> <id>  (SIGKILL, as a crashed process)
    local key=$1-$2
    kill -KILL "${pid[$key]}" 2>/dev/null || fail "$key already gone"
    wait "${pid[$key]}" 2>/dev/null || true
    unset 'pid[$key]'
}
status() {   # status <group> <base> <id>
    local n
    n=$(uid_)
    call "status-$1-$3-$n" 20 ./node status "$1" "$2" "$3"
    cat "$out/run/status-$1-$3-$n.out"
}
boot() {    # boot <group> <base>: init empty disks, start three nodes, wait for a leader
    local g=$1 b=$2 id s
    for id in "${members[@]}"; do
        mkdir -p "$out/data/$g/$id"
        call "init-$g-$id" 30 ./node init "$g" "$b" "$id" "$out/data"
        start "$g" "$b" "$id"
    done
    ready "$g" "$b"
}
ready() {   # ready <group> <base>: wait until one member is a leader and answers a read
    local g=$1 b=$2 id s probe
    for _ in {1..150}; do
        for id in "${members[@]}"; do
            [[ -n ${pid[$g-$id]:-} ]] || continue
            s=$(status "$g" "$b" "$id" || true)
            if [[ $s == leader/* ]]; then
                probe=$(call "leader-probe-$g-$id" 30 ./node get "$g" "$b" "$id" ping 0 ping && cat "$out/run/leader-probe-$g-$id.out" || true)
                if [[ $probe == unknown || $probe == owner_required ]]; then leader[$g]=$id; log "leader $g=$id"; return; fi
            fi
        done
        sleep .2
    done
    fail "no leader for $g"
}
boot_untouched() {   # restart <group> <base> with the former disks
    local g=$1 b=$2 id
    for id in "${members[@]}"; do start "$g" "$b" "$id"; done
    ready "$g" "$b"
}
stop_group() { local id; for id in "${members[@]}"; do stop "$1" "$id"; done; }
revision() {   # revision <group> <base> -> state|N or receipt|N|applied/N+1/... of the consume key
    local g=$1 b=$2 id r
    for id in "${leader[$1]}" "${members[@]}"; do
        [[ -n ${pid[$g-$id]:-} ]] || continue
        r=$(ask "$g" "$b" "$id" "$(sha "parallel/1/$g/consume")") || continue
        [[ $r == state\|* || $r == receipt\|* ]] && { echo "$r"; return; }
    done
    fail "no consume view for $g"
}
rev_of() { local r=${1#*|}; echo "${r%%|*}"; }                      # the revision field of a view reply
catalog_end() {   # the end of the catalog is the revision of its main register
    local id r
    for id in "${leader[$CATALOG]}" "${members[@]}"; do
        r=$(ask "$CATALOG" "$CBASE" "$id" "$(slot 0)") || continue
        [[ $r == state\|* ]] && { echo "${r#state|}" | cut -d'|' -f1; return; }
    done
    fail "catalog unavailable"
}
hint() {   # hint <position> -> opening digest of the stored position
    local r
    r=$(ask "$CATALOG" "$CBASE" "${leader[$CATALOG]}" "$(slot "$1")")
    [[ $r == receipt\|$(( $1 - 1 ))\|applied/$1/* ]] || fail "position $1 is $r"
    printf %s "${r#receipt|}" | cut -d/ -f3- | b64d >"$out/run/hint-$1.json"
    jq -er .opening "$out/run/hint-$1.json"
}
wait_end() {   # wait_end <expected end>
    local i e
    for i in {1..300}; do
        e=$(catalog_end) || true
        [[ $e == "$1" ]] && { log "catalog end=$1 after $i reads"; return; }
        sleep .02
    done
    fail "catalog end is $e, expected $1"
}
parallel() {   # parallel <action> <group> <base> <args...>
    local n
    n=$(uid_)
    call "parallel-$1-$n" "$CALL" ./cluster raft-parallel "$2" "$3" "${@:4}"
    cat "$out/run/parallel-$1-$n.out"
}
scan() {    # scan <after> <limit> <through>
    local n
    n=$(uid_)
    call "scan-$1-$2-$3-$n" "$CALL" ./cluster raft-catalog "$CATALOG" "$CBASE" scan "$1" "$2" "$3"
    cat "$out/run/scan-$1-$2-$3-$n.out"
}
outcomes() { jq -cr '[.through, .next, .more, ([.visits[] | "\(.position):\(.outcome)"] | join(","))] | @tsv' <<<"$1"; }
cat_open() {   # cat_open <label> <target> <base> <deadline>; prints receipt file name
    local n
    n=$(uid_)
    PARALLEL_DEADLINE=$4 call "catalog-open-$3-$n" "$CALL" ./cluster raft-catalog "$CATALOG" "$CBASE" open "$2" "$3"
    echo "$out/run/catalog-open-$3-$n.out"
}
watches=()
watch() {   # watch <name> [seconds]
    local limit=${2:-240}
    timeout --kill-after=5 "$limit" ./cluster raft-catalog "$CATALOG" "$CBASE" watch >"$out/run/watch-$1.out" 2>"$out/run/watch-$1.err" &
    watches+=("$1=$!")
    printf 'watch-%s\ttimeout=%s\t raft-catalog %s %s watch\n' "$1" "$limit" "$CATALOG" "$CBASE" >>"$out/commands.log"
}
unwatch() {
    local w name pid_
    for w in "${watches[@]}"; do
        name=${w%%=*}; pid_=${w#*=}
        kill -TERM "$pid_" 2>/dev/null || true
        wait "$pid_" 2>/dev/null || true
        printf 'watch-%s\tstopped (TERM)\n' "$name" >>"$out/status.tsv"
    done
    watches=()
}
wait_revision() {   # wait_revision <group> <base> <prefix> <seconds>
    local i r
    for i in $(seq 1 $(( $4 * 10 ))); do
        r=$(revision "$1" "$2") || true
        [[ $r == $3* ]] && { echo "$r|$i"; return; }
        sleep .1
    done
    fail "$1 consume is '$r', expected $3*"
}

future=$(( $(date +%s%3N) + 3600000 ))
pass() { echo "PASS $*" >>"$out/pass.log"; log "$*"; }

# ---- 0. catalog and first groups ---------------------------------------------------------
boot "$CATALOG" "$CBASE"
boot "$FIRST" "$FBASE"
[[ $(catalog_end) == 0 ]] || fail "catalog is not empty"

# ---- 1. open first twice through the catalog ---------------------------------------------
a=$(cat_open first "$FIRST" "$FBASE" "$future")
b=$(cat_open first "$FIRST" "$FBASE" "$future")
cmp "$a" "$b" || fail "second catalog open of first differs"
[[ $(parallel open "$FIRST" "$FBASE" open - - 0) == "$(cat "$a")" ]] || fail "plain open differs from catalog receipt"
[[ $(catalog_end) == 1 ]] || fail "first registered twice"
[[ $(hint 1) == "$(opening_of "$a")" && $(jq -r .group "$out/run/hint-1.json") == "$FIRST" ]] || fail "position 1 hint"
[[ $(jq -e '.ok==true and .job=="first" and (.left|test("^[0-9a-f]{64}$"))' "$a") == true ]] || fail "receipt shape"
r=$(revision "$FIRST" "$FBASE"); [[ ${r%%|*} == state && $(rev_of "$r") == 1 ]] || fail "first consume $r"
page=$(scan 0 64 0); [[ $(outcomes "$page") == $'1\t1\tfalse\t1:deadline_pending' ]] || fail "scan $page"
cp "$a" "$out/first-original.out"
pass "1 catalog open twice: same receipt, end=1, position1=$(opening_of "$a" | cut -c1-12) scan=$(outcomes "$page" | cut -f4)"

# ---- 2. replaced first with empty disks: stale opening -------------------------------------
stop_group "$FIRST"
page=$(scan 0 64 0); [[ $(outcomes "$page") == $'1\t1\tfalse\t1:discovery_unavailable' ]] || fail "stopped first: $page"
rm -rf "$out/data/$FIRST"
boot "$FIRST" "$FBASE"
PARALLEL_DEADLINE=1 call plain-open-first 60 ./cluster raft-parallel "$FIRST" "$FBASE" open - - 0
new="$out/run/plain-open-first.out"
[[ $(opening_of "$new") != "$(opening_of "$a")" ]] || fail "replaced opening equals the old one"
before=$(revision "$FIRST" "$FBASE")
page=$(scan 0 64 0)
[[ $(outcomes "$page") == $'1\t1\tfalse\t1:stale_opening' ]] || fail "scan $page"
[[ $(revision "$FIRST" "$FBASE") == "$before" && $(rev_of "$before") == 1 ]] || fail "scan wrote to replaced first"
[[ $(catalog_end) == 1 ]] || fail "scan registered"
open_key=$(sha "parallel/1/$FIRST/open"); consume_key=$(sha "parallel/1/$FIRST/consume")
stored=$(ask "$FIRST" "$FBASE" "${leader[$FIRST]}" "$open_key")     # receipt|0|applied/1/<base64 body>
[[ $stored == receipt\|0\|applied/1/* ]] || fail "replaced opening view $stored"
printf %s "$stored" | cut -d/ -f3- | tr -d '\n' >"$out/run/first-replaced-stored.b64"   # exactly the value the node hashes
b64d <"$out/run/first-replaced-stored.b64" >"$out/run/first-replaced-stored.json"
cmp "$out/run/first-replaced-stored.json" <(body_of "$new") || fail "stored opening differs from the plain open receipt"
# The catalog writes the stop only with put-if- bound to the opening bytes. A foreign hash
# with the current revision must be refused on the leader and change nothing.
for foreign in 0000000000000000000000000000000000000000000000000000000000000000 "$(sha foreign)" "$(opening_of "$a")"; do
    call "put-if-foreign-${foreign:0:8}" 30 ./node "put-if-$foreign" "$FIRST" "$FBASE" "${leader[$FIRST]}" "$consume_key" 1 "stop1~x~y~$(printf %s foreign | base64 -w0)"
    [[ $(cat "$out/run/put-if-foreign-${foreign:0:8}.out") == stale_opening ]] || fail "foreign put-if accepted: $(cat "$out/run/put-if-foreign-${foreign:0:8}.out")"
done
[[ $(revision "$FIRST" "$FBASE") == "$before" ]] || fail "foreign put-if changed the revision"
# The hash the host would use, sent through the plain node protocol, is the control that the
# path itself works up to the revision check: an outdated revision answers busy.
call put-if-right-hash-stale-rev 30 ./node "put-if-$(sha256sum "$out/run/first-replaced-stored.b64" | cut -c1-64)" "$FIRST" "$FBASE" "${leader[$FIRST]}" "$consume_key" 0 "stop1~x~y~$(printf %s foreign | base64 -w0)"
[[ $(cat "$out/run/put-if-right-hash-stale-rev.out") == busy ]] || fail "control $(cat "$out/run/put-if-right-hash-stale-rev.out")"
[[ $(revision "$FIRST" "$FBASE") == "$before" ]]
cp "$new" "$out/first-replaced.out"
pass "2 replaced first: scan=1:stale_opening revision=1 put-if foreign x3=stale_opening control busy"

# ---- 3. coordinator loss during registration of second, catalog restart --------------------
through=$(jq -r .through <<<"$page")           # old pass boundary = 1
[[ $through == 1 ]]
boot "$SECOND" "$SBASE"
# The coordinator writes the catalog position first and the target group second, about
# 60 ms apart. The catalog leader encodes its journal in the round that proposes the
# write. SIGSTOP at the first byte change holds the coordinator on the catalog answer,
# before it can send anything to the target; then it is killed.
journal=$out/data/$CATALOG/${leader[$CATALOG]}/journal
[[ -f $journal ]]
size=$(stat -c %s "$journal")
t0=$(date +%s%N)
PARALLEL_DEADLINE=1 ./cluster raft-catalog "$CATALOG" "$CBASE" open "$SECOND" "$SBASE" >"$out/run/catalog-open-second-killed.out" 2>"$out/run/catalog-open-second-killed.err" &
coordinator=$!
printf 'catalog-open-second\tPARALLEL_DEADLINE=1\t./cluster raft-catalog %s %s open %s %s\t(background, SIGKILL)\n' "$CATALOG" "$CBASE" "$SECOND" "$SBASE" >>"$out/commands.log"
for _ in {1..20000}; do
    [[ $(stat -c %s "$journal") != "$size" ]] && break
done
[[ $(stat -c %s "$journal") != "$size" ]] || fail "catalog journal did not change"
t1=$(date +%s%N)
kill -STOP "$coordinator"
t2=$(date +%s%N)
open_key_second=$(sha "parallel/1/$SECOND/open")
held=$(ask "$SECOND" "$SBASE" "${leader[$SECOND]}" "$open_key_second")
[[ $held == state\|0\|* ]] || fail "SIGSTOP came after the target commit ($held); rerun"
log "journal changed $(( (t1 - t0) / 1000000 )) ms after the coordinator start, SIGSTOP +$(( (t2 - t1) / 1000 )) us, target still unopened"
wait_end 2
kill -KILL "$coordinator"
rc=0; wait "$coordinator" 2>/dev/null || rc=$?
unset coordinator
[[ $rc == 137 ]] || fail "coordinator exit $rc, not SIGKILL"
[[ $(ask "$SECOND" "$SBASE" "${leader[$SECOND]}" "$open_key_second") == "$held" ]] ||
    fail "second holds a job although its coordinator was killed before the target write"
log "coordinator stopped on the catalog write and killed (exit $rc); second still unopened"
hint 2 >/dev/null
[[ $(jq -r .group "$out/run/hint-2.json") == "$SECOND" ]] || fail "position 2 group"
hint2=$(jq -r .opening "$out/run/hint-2.json")
# The old pass boundary hides the new position.
page=$(scan 0 64 "$through"); [[ $(outcomes "$page") == $'1\t1\tfalse\t1:stale_opening' ]] || fail "old boundary $page"
# At the current boundary the second position is visible; its target may not hold the job yet.
page=$(scan 0 64 0); read -r t n m o < <(outcomes "$page")
[[ $t == 2 && $n == 2 && $m == false && $o == 1:stale_opening,2:* ]] || fail "current boundary $page"
[[ ${o#1:stale_opening,2:} == stale_opening || ${o#1:stale_opening,2:} == job_not_open ]] || fail "second outcome $o"
log "second right after the kill: ${o#1:stale_opening,}"
c=$(cat_open second "$SECOND" "$SBASE" 1)      # retry with the original parameters
[[ $(opening_of "$c") == "$hint2" ]] || fail "retry registered a different opening"
[[ $(catalog_end) == 2 ]] || fail "retry added a position"
[[ $(parallel open "$SECOND" "$SBASE" open - - 0) == "$(cat "$c")" ]] || fail "second does not hold the catalog receipt"
cp "$c" "$out/second.out"
# Catalog restart on the former disks: both positions and the end survive.
for p in 1 2; do hint $p >"$out/run/hint-$p.before"; done
end_before=$(catalog_end)
stop_group "$CATALOG"; boot_untouched "$CATALOG" "$CBASE"
[[ $(catalog_end) == "$end_before" ]]
for p in 1 2; do [[ $(hint $p) == "$(cat "$out/run/hint-$p.before")" ]]; done
# Only the old boundary is scanned here: position 2 must still be stopped by the watches, not by hand.
page=$(scan 0 64 "$through"); [[ $(outcomes "$page") == $'1\t1\tfalse\t1:stale_opening' ]] || fail "after restart $page"
[[ $(revision "$SECOND" "$SBASE") == state\|1\|* ]] || fail "second was stopped before the watches"
pass "3 coordinator SIGKILL exit=137 old-boundary=$(outcomes "$(scan 0 64 "$through")" | cut -f4) retry=same-opening end=2 catalog-restart=kept"

# ---- 4. two watches by the catalog address only ---------------------------------------------
watch one; watch two
sleep 1
[[ $(revision "$FIRST" "$FBASE") == state\|1\|* ]] || fail "watch touched replaced first before manual scan"
# A stopped job is the second revision of its consume key holding the stop record.
r=$(wait_revision "$SECOND" "$SBASE" 'state|2|stop1~' 90)
reads=${r##*|}; r=${r%|*}
log "second reached revision 2 after $reads consume reads with two watches running"
printf %s "${r#state|2|stop1~}" | cut -d'~' -f3- | b64d >"$out/second-stop.json"
jq -e '.ok==true and .state=="stopping" and .reason=="expire"' "$out/second-stop.json" >/dev/null || fail "stop record $r"
[[ $(parallel open "$SECOND" "$SBASE" open - - 0) == "$(cat "$c")" ]] || fail "stopping changed the opening"
[[ $(parallel open "$FIRST" "$FBASE" open - - 0) == "$(cat "$new")" && $(revision "$FIRST" "$FBASE") == "$before" ]] || fail "replaced first changed"
page=$(scan 0 64 0)
[[ $(outcomes "$page") == $'2\t2\tfalse\t1:stale_opening,2:stopping' ]] || fail "repeated scan $page"
r2=$(revision "$SECOND" "$SBASE")
[[ $r2 == "$r" ]] || fail "repeated scan wrote again: now ${r2:0:60}"
pass "4 two watches: second revision=2 before manual scan, replaced first revision=1, scan=1:stale_opening,2:stopping"

# ---- 5. explicit registration of the replaced first, third position ------------------------
[[ $(catalog_end) == 2 ]]
d=$(cat_open first "$FIRST" "$FBASE" 1)
cmp "$d" "$new" || fail "catalog open of replaced first returned other bytes"
[[ $(catalog_end) == 3 ]] || fail "third position"
[[ $(hint 3) == "$(opening_of "$new")" && $(hint 1) == "$(opening_of "$a")" ]] ||
    fail "positions 1 and 3"
page=$(scan 0 64 0)
[[ $(outcomes "$page") == $'3\t3\tfalse\t1:stale_opening,2:stopping,3:stopping' ]] || fail "after registration $page"
first_stopped=$(revision "$FIRST" "$FBASE"); [[ $first_stopped == state\|2\|stop1~* ]] || fail "replaced first after its stop: $first_stopped"
[[ $(parallel open "$FIRST" "$FBASE" open - - 0) == "$(cat "$new")" ]] || fail "stop changed the replaced opening"
pass "5 explicit registration: end=3 position1=stale_opening scan=$(outcomes "$page" | cut -f4)"

# ---- 6. concurrent registration and duplicate watches --------------------------------------
boot "$THIRD" "$TBASE"
: >"$out/run/concurrent.out"
pids=()
for i in 1 2 3 4 5 6; do
    PARALLEL_DEADLINE=$future call "catalog-open-third-$i" "$CALL" ./cluster raft-catalog "$CATALOG" "$CBASE" open "$THIRD" "$TBASE" &
    pids+=($!)
done
rcs=()
for p in "${pids[@]}"; do wait "$p" || rcs+=($?); done
((${#rcs[@]} == 0)) || fail "concurrent opens exit ${rcs[*]}"
for i in 2 3 4 5 6; do cmp "$out/run/catalog-open-third-1.out" "$out/run/catalog-open-third-$i.out" || fail "concurrent open $i differs"; done
[[ $(catalog_end) == 4 ]] || fail "concurrent opens added more than one position"
[[ $(hint 4) == "$(opening_of "$out/run/catalog-open-third-1.out")" ]]
pids=()
for i in 1 2 3; do
    PARALLEL_DEADLINE=$future call "catalog-open-third-again-$i" "$CALL" ./cluster raft-catalog "$CATALOG" "$CBASE" open "$THIRD" "$TBASE" &
    pids+=($!)
done
rcs=()
for p in "${pids[@]}"; do wait "$p" || rcs+=($?); done
((${#rcs[@]} == 0)) || fail "repeat opens exit ${rcs[*]}"
for i in 1 2 3; do cmp "$out/run/catalog-open-third-1.out" "$out/run/catalog-open-third-again-$i.out" || fail "repeat $i differs"; done
[[ $(catalog_end) == 4 ]] || fail "repeats moved the end"
[[ $(hint 2) == "$hint2" ]]
[[ $(hint 1) == "$(opening_of "$a")" && $(hint 3) == "$(opening_of "$new")" ]]
r=$(revision "$THIRD" "$TBASE"); [[ ${r%%|*} == state && $(rev_of "$r") == 1 ]] || fail "third $r"
page=$(scan 0 2 0); read -r t n m o < <(outcomes "$page")
[[ $t == 4 && $n == 2 && $m == true && $o == 1:stale_opening,2:stopping ]] || fail "page one $page"
page=$(scan "$n" 2 "$t"); read -r t n m o < <(outcomes "$page")
[[ $t == 4 && $n == 4 && $m == false && $o == 3:stopping,4:deadline_pending ]] || fail "page two $page"
[[ $(scan 0 64 5) == *invalid_cursor* ]] || fail "through above the end accepted"
pass "6 concurrent registration: six opens one receipt, end=4, repeats end=4, pages=$(outcomes "$(scan 0 2 0)" | cut -f4)|$(outcomes "$(scan 2 2 4)" | cut -f4)"

# ---- 7. stop the watches: both alive until TERM, nothing written by a hint alone -------------
for w in "${watches[@]}"; do kill -0 "${w#*=}" || fail "watch ${w%%=*} died early"; done
[[ $(revision "$FIRST" "$FBASE") == "$first_stopped" && $(revision "$THIRD" "$TBASE") == state\|1\|* ]] || fail "a watch stopped a pending job"
unwatch
for w in one two; do
    [[ $(cat "$out/run/watch-$w.out") == "" ]] || fail "watch $w printed: $(cat "$out/run/watch-$w.out")"
    [[ $(cat "$out/run/watch-$w.err") == "" ]] || fail "watch $w stderr: $(cat "$out/run/watch-$w.err")"
done
[[ $(catalog_end) == 4 ]]
pass "7 watches: both alive until TERM, pending jobs untouched, end=4"

# ---- 8. full restart of every group on the former disks --------------------------------------
for g in "$CATALOG" "$FIRST" "$SECOND" "$THIRD"; do stop_group "$g"; done
boot_untouched "$CATALOG" "$CBASE"; boot_untouched "$FIRST" "$FBASE"; boot_untouched "$SECOND" "$SBASE"; boot_untouched "$THIRD" "$TBASE"
[[ $(catalog_end) == 4 ]]
[[ $(parallel open "$FIRST" "$FBASE" open - - 0) == "$(cat "$new")" ]]
[[ $(parallel open "$SECOND" "$SBASE" open - - 0) == "$(cat "$c")" ]]
[[ $(parallel open "$THIRD" "$TBASE" open - - 0) == "$(cat "$out/run/catalog-open-third-1.out")" ]]
page=$(scan 0 64 0)
[[ $(outcomes "$page") == $'4\t4\tfalse\t1:stale_opening,2:stopping,3:stopping,4:deadline_pending' ]] || fail "after full restart $page"
pass "8 full restart: receipts and scan unchanged, end=4"

stop_group "$CATALOG"; stop_group "$FIRST"; stop_group "$SECOND"; stop_group "$THIRD"
[[ -z $(jobs -p) ]] || fail "a process outlived the scenario"
trap - EXIT
echo "PASS local cluster parallel catalog ($out)"
