#!/bin/bash
# proof.sh - the proof of the ownership of an instance between real processes (design 0.36, section 4; E1).
#
# Why: `std.fs` of Oracle 0.1.19 has no flock; the lock of src/durable/lock.nv stands on `create_new` (O_EXCL), the record
# of the owner (pid, its start time, the boot of the kernel, a token) and the rename of the file of a dead owner. The design
# lets dispatch lean on it only after these are shown on real processes:
#   1. two processes: the second is refused while the first is inside, and takes the lock after the release;
#   2. the owner is killed with SIGKILL inside: the next process replaces it in one take (the pid of the replaced
#      owner is in its answer), at once, and the log shows who was inside;
#   3. six processes race: every one gets the lock, one at a time (the log alternates enter/exit);
#   4. the owner died between the file and its record (an empty record): the grace period, then the record is replaced;
#   5. the record does not reach the disk: the take fails, no file stays, the next take is free at once; an unwritable
#      folder: the take fails and nothing is written;
#   6. the sync of a folder entry is checked: a folder that is there syncs; a folder that is not there is refused
#      (the raw `Fs.fsync_dir` of the std answers 0 there — the proof showed it — so the folder is opened as a directory).
# Run: sh proof.sh ./lock_probe        (the program is built from probes/lock_probe/main.nv)
set -u
P=${1:?pass the built lock_probe}
P=$(cd "$(dirname "$P")" && pwd)/$(basename "$P")
root=$(mktemp -d /tmp/lock-proof.XXXXXX)
fails=0

say() { printf '%s\n' "$*"; }
test -x "$P" || { say "the program is not there: $P"; exit 2; }
check() { # check <name> <condition...>
    local name=$1; shift
    if "$@"; then say "PASS $name"; else say "FAIL $name"; fails=$((fails + 1)); fi
}
has() { grep -q "$2" "$1"; }
lacks() { test -e "$1" && ! grep -q "$2" "$1"; }
# the log of one folder alternates enter and exit (a killed owner leaves an enter without an exit, which is allowed)
alternates() {
    awk '
        $1 == "enter" { if (inside == 1) { bad = 1 }; inside = 1 }
        $1 == "exit"  { if (inside != 1) { bad = 1 }; inside = 0 }
        END { exit bad ? 1 : 0 }' "$1"
}
wait_for() { # wait_for <file> <text> <tenths of a second>
    local i=0
    while [ "$i" -lt "$3" ] && ! has "$1" "$2"; do i=$((i + 1)); sleep 0.1; done
    has "$1" "$2"
}

# ---- 1. two processes ------------------------------------------------------------------------------------------
d=$root/one; mkdir -p "$d"
"$P" hold "$d" inst A 1200 > "$d/A.out" 2>&1 &
pa=$!
check "1 the first takes the lock" wait_for "$d/A.out" "inside A" 50
"$P" wait "$d" inst B 600 > "$d/B.out" 2>&1
check "1 the second is refused while the first is inside" has "$d/B.out" "held $pa"
check "1 the second never got inside" has "$d/B.out" "not taken B"
lacks "$d/log" "enter B" && check "1 the log has no enter of the second" true || check "1 the log has no enter of the second" false
wait "$pa"
check "1 the first released" has "$d/A.out" "released A"
"$P" wait "$d" inst C 800 > "$d/C.out" 2>&1
check "1 the third takes the lock after the release" has "$d/C.out" "taken C"
check "1 the log alternates enter and exit" alternates "$d/log"

# ---- 2. the owner is killed inside -----------------------------------------------------------------------------
d=$root/kill; mkdir -p "$d"
"$P" hold "$d" inst A 60000 > "$d/A.out" 2>&1 &
pa=$!
check "2 the owner is inside" wait_for "$d/A.out" "inside A" 50
kill -9 "$pa"; wait "$pa" 2>/dev/null
check "2 the lock file stayed after SIGKILL" test -e "$d/inst.lock"
t0=$(date +%s%N)
"$P" wait "$d" inst B 5000 > "$d/B.out" 2>&1
t1=$(date +%s%N)
check "2 the next process replaced the dead owner" has "$d/B.out" "taken B replaced=$pa "
[ $(( (t1 - t0) / 1000000 )) -lt 2500 ] && check "2 at once, without the grace period" true || check "2 at once, without the grace period" false
check "2 the log: the killed owner entered, the next entered after it" bash -c "awk 'NR==1&&\$0!=\"enter A\"{bad=1} NR==2&&\$0!=\"enter B\"{bad=1} NR==3&&\$0!=\"exit B\"{bad=1} END{exit bad||NR!=3}' '$d/log'"
check "2 the record names the live owner at the end: nobody" bash -c "test ! -e '$d/inst.lock'"

# ---- 3. six processes race -------------------------------------------------------------------------------------
d=$root/race; mkdir -p "$d"
for i in 1 2 3 4 5 6; do "$P" wait "$d" inst "T$i" 15000 > "$d/T$i.out" 2>&1 & done
wait
ok=0
for i in 1 2 3 4 5 6; do has "$d/T$i.out" "taken T$i" && ok=$((ok + 1)); done
check "3 every one of the six got the lock" test "$ok" -eq 6
check "3 one at a time: the log alternates" alternates "$d/log"
check "3 six enters and six exits" bash -c "test \$(grep -c '^enter' '$d/log') -eq 6 -a \$(grep -c '^exit' '$d/log') -eq 6"

# ---- 4. the owner died between the file and its record ---------------------------------------------------------
d=$root/torn; mkdir -p "$d"
: > "$d/inst.lock"
t0=$(date +%s%N)
"$P" wait "$d" inst B 9000 > "$d/B.out" 2>&1
t1=$(date +%s%N)
check "4 the empty record is held for the grace period" has "$d/B.out" "unreadable B"
check "4 then it is replaced" has "$d/B.out" "taken torn B"
[ $(( (t1 - t0) / 1000000 )) -ge 1900 ] && check "4 not before the grace period (2 s)" true || check "4 not before the grace period (2 s)" false

# ---- 5. a failure of the take -----------------------------------------------------------------------------------
d=$root/fail; mkdir -p "$d"
"$P" failrecord "$d" inst F > "$d/F.out" 2>&1
check "5 the take fails when the record is not on the disk" has "$d/F.out" "failed take: injected"
check "5 no file stays" has "$d/F.out" "clean"
check "5 the next take is free at once" has "$d/F.out" "next taken"
d=$root/readonly; mkdir -p "$d"; chmod 555 "$d"
"$P" hold "$d" inst X 0 > "$d.out" 2>&1
check "5 an unwritable folder: the take fails" has "$d.out" "failed create_new"
check "5 an unwritable folder: nothing is written" bash -c "test -z \"\$(ls -A '$d')\""
chmod 755 "$d"

# ---- 6. the sync of a folder entry is checked ------------------------------------------------------------------
"$P" fsync "$root" n t > "$root/fsync-ok.out" 2>&1
check "6 a folder that is there syncs" has "$root/fsync-ok.out" "fsync ok"
"$P" fsync "$root/no/such" n t > "$root/fsync-no.out" 2>&1
check "6 a folder that is not there is refused" has "$root/fsync-no.out" "fsync refused open_dir"

rm -rf "$root"
if [ "$fails" -eq 0 ]; then say "lock proof: all passed"; else say "lock proof: $fails failed"; exit 1; fi
