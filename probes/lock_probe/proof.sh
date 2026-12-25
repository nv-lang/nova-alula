#!/bin/bash
# proof.sh - the proof of the ownership of an instance between real processes (design 0.36, section 4; E1).
#
# Why: `std.fs` of Oracle 0.1.19 has no flock; the lock of src/durable/lock.nv is `flock(2)` of Linux on the descriptor of a
# stable file, taken through an `extern "C"` call. The design lets dispatch lean on it only after these are shown on real
# processes — nothing is taken from an owner by time or by an operation on a path:
#   1. two processes: the second is refused while the first is inside, and takes the lock after the release;
#   2. the owner is stopped (SIGSTOP) for 3 s — longer than any grace period of the protocol that was refused: the other
#      process is refused all along; continued, the owner goes out and releases; the next takes the lock;
#   3. the owner is killed with SIGKILL inside: the kernel releases the lock, the next process takes it at once (no grace),
#      and the log shows who was inside;
#   4. six processes race over the lock of a killed owner: every one gets it, one at a time (the log alternates enter/exit)
#      — the case of the review of 7994a82 (two finders and one dead note), between processes;
#   5. the note does not reach the disk: the take fails, no note stays, the lock is given back; an unwritable folder: the
#      take fails and nothing is written; a note that cannot be read while the owner holds: a refusal with an unknown pid;
#   6. the sync of a folder entry is checked: a folder that is there syncs; a folder that is not there is refused;
#   7. a second release of one lock does not compile (the `Lock` is a consume type, D131); one release and the probe do;
#   8. a temporary file left by a stop before the rename no longer blocks the next take, snapshot or journal line.
# Run: sh proof.sh <the built lock_probe>        (built from probes/lock_probe/main.nv; needs `nova` in PATH)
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
has() { test -e "$1" && grep -q "$2" "$1"; }
lacks() { test -e "$1" && ! grep -q "$2" "$1"; }
# the log of one folder alternates enter and exit
alternates() {
    awk '
        $1 == "enter" { if (inside == 1) { bad = 1 }; inside = 1 }
        $1 == "exit"  { if (inside != 1) { bad = 1 }; inside = 0 }
        END { exit bad ? 1 : 0 }' "$1"
}
# ... after a first line `enter A` of an owner that was killed inside (it never exited)
alternates_after_killed() {
    awk 'NR == 1 { if (!($1 == "enter" && $2 == "A")) { exit 1 }; next }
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
check "1 the second is refused while the first is inside" has "$d/B.out" "refused B pid=$pa"
check "1 the second never got inside" has "$d/B.out" "not taken B"
check "1 the log has no enter of the second" lacks "$d/log" "enter B"
wait "$pa"
check "1 the first released" has "$d/A.out" "released A"
"$P" wait "$d" inst C 800 > "$d/C.out" 2>&1
check "1 the third takes the lock after the release" has "$d/C.out" "taken C"
check "1 the log alternates enter and exit" alternates "$d/log"

# ---- 2. the owner is stopped: the lock is kept, nothing is taken by time ----------------------------------------
d=$root/stop; mkdir -p "$d"
"$P" stop "$d" inst A > "$d/A.out" 2>&1 &
pa=$!
check "2 the owner is inside and stopped" wait_for "$d/A.out" "stopped" 50
"$P" wait "$d" inst B 3000 > "$d/B.out" 2>&1
check "2 three seconds of waiting: refused all along" has "$d/B.out" "not taken B"
check "2 the refusal names the stopped owner" has "$d/B.out" "refused B pid=$pa"
check "2 the lock file stayed where it was (no rename, no removal by a finder)" test -e "$d/inst.lock"
kill -CONT "$pa"; wait "$pa"
check "2 continued, the owner released" has "$d/A.out" "released A"
"$P" wait "$d" inst C 800 > "$d/C.out" 2>&1
check "2 the next takes the lock after the release" has "$d/C.out" "taken C"
check "2 the log alternates enter and exit" alternates "$d/log"

# ---- 3. the owner is killed inside -----------------------------------------------------------------------------
d=$root/kill; mkdir -p "$d"
"$P" hold "$d" inst A 60000 > "$d/A.out" 2>&1 &
pa=$!
check "3 the owner is inside" wait_for "$d/A.out" "inside A" 50
kill -9 "$pa"; wait "$pa" 2>/dev/null
check "3 the lock file stayed after SIGKILL" test -e "$d/inst.lock"
t0=$(date +%s%N)
"$P" wait "$d" inst B 5000 > "$d/B.out" 2>&1
t1=$(date +%s%N)
check "3 the kernel released the lock: the next took it" has "$d/B.out" "taken B"
[ $(( (t1 - t0) / 1000000 )) -lt 1000 ] && check "3 at once, without any grace period" true || check "3 at once, without any grace period" false
check "3 the log: the killed owner entered, the next entered after it" bash -c "awk 'NR==1&&\$0!=\"enter A\"{bad=1} NR==2&&\$0!=\"enter B\"{bad=1} NR==3&&\$0!=\"exit B\"{bad=1} END{exit bad||NR!=3}' '$d/log'"
check "3 no note is left at the end" bash -c "test ! -e '$d/inst.owner'"

# ---- 4. six processes race over the lock of a killed owner -----------------------------------------------------
d=$root/race; mkdir -p "$d"
"$P" hold "$d" inst A 60000 > "$d/A.out" 2>&1 &
pa=$!
check "4 the owner is inside" wait_for "$d/A.out" "inside A" 50
kill -9 "$pa"; wait "$pa" 2>/dev/null
for i in 1 2 3 4 5 6; do "$P" wait "$d" inst "T$i" 15000 > "$d/T$i.out" 2>&1 & done
wait
ok=0
for i in 1 2 3 4 5 6; do has "$d/T$i.out" "taken T$i" && ok=$((ok + 1)); done
check "4 every one of the six got the lock" test "$ok" -eq 6
check "4 one at a time: the log alternates after the killed owner" alternates_after_killed "$d/log"
check "4 seven enters, six exits (the killed owner never exited)" bash -c "test \$(grep -c '^enter' '$d/log') -eq 7 -a \$(grep -c '^exit' '$d/log') -eq 6"

# ---- 5. failures of the take -----------------------------------------------------------------------------------
d=$root/fail; mkdir -p "$d"
"$P" failnote "$d" inst F > "$d/F.out" 2>&1
check "5 the take fails when the note is not on the disk" has "$d/F.out" "failed take: injected"
check "5 no note stays" has "$d/F.out" "no note"
check "5 the lock was given back: the next take is free at once" has "$d/F.out" "next taken"
d=$root/readonly; mkdir -p "$d"; chmod 555 "$d"
"$P" hold "$d" inst X 0 > "$d.out" 2>&1
check "5 an unwritable folder: the take fails" has "$d.out" "failed open"
check "5 an unwritable folder: nothing is written" bash -c "test -z \"\$(ls -A '$d')\""
chmod 755 "$d"
d=$root/note; mkdir -p "$d"
"$P" hold "$d" inst A 2500 > "$d/A.out" 2>&1 &
pa=$!
check "5 the owner is inside" wait_for "$d/A.out" "inside A" 50
chmod 000 "$d/inst.owner"
"$P" wait "$d" inst B 300 > "$d/B.out" 2>&1
check "5 a note that cannot be read: a refusal with an unknown pid" has "$d/B.out" "refused B pid=0"
check "5 ... and nothing is taken" has "$d/B.out" "not taken B"
chmod 644 "$d/inst.owner"; wait "$pa"

# ---- 6. the sync of a folder entry is checked ------------------------------------------------------------------
"$P" fsync "$root" n t > "$root/fsync-ok.out" 2>&1
check "6 a folder that is there syncs" has "$root/fsync-ok.out" "fsync ok"
"$P" fsync "$root/no/such" n t > "$root/fsync-no.out" 2>&1
check "6 a folder that is not there is refused" has "$root/fsync-no.out" "fsync refused open_dir"

# ---- 7. a second release is refused by the compiler (the review of 12060c7) -------------------------------------
# The review reproduced, on a copyable `Lock` with `fd int`: take A -> release(A) -> take B -> release(A) again -> take C
# is Taken. `Lock` is a consume type: there is no copy to release twice. The source `bad/double_release.nv.txt` is kept with
# that suffix so the build of the probe never meets it; here it is checked as a module of the package.
here=$(cd "$(dirname "$0")" && pwd)
check "7 the double release is refused by the compiler, D131" bash -c "cd '$here' && cp bad/double_release.nv.txt bad/double_release.nv && nova check bad/double_release.nv > '$root/bad.out' 2>&1; rc=\$?; rm -f bad/double_release.nv; test \$rc -eq 1"
check "7 ... and the error names the consumed value" has "$root/bad.out" "D131"
check "7 the same take with one release passes the compiler" bash -c "cd '$here' && awk '!/release\\(a\\)/ || !n++' bad/double_release.nv.txt > bad/double_release.nv && nova check bad/double_release.nv > '$root/once.out' 2>&1; rc=\$?; rm -f bad/double_release.nv; test \$rc -eq 0"
check "7 ... with no error in the output" lacks "$root/once.out" "error"
check "7 the probe itself passes the compiler" bash -c "cd '$here' && nova check main.nv > '$root/main.out' 2>&1 && ! grep -q 'error' '$root/main.out'"

# ---- 8. a temporary file left by a stop between the `create_new` and the rename (the review of 12060c7) --------------
# The note, the snapshot and the first line of the journal are written through a temporary file of a fixed name. A stop
# before the rename left it behind, and the next takes failed for ever ("the note is not on the disk"). The owner is the one
# writer: the next write removes the leftover first.
d=$root/stale; mkdir -p "$d"
printf 'par' > "$d/inst.owner.owner.tmp"
"$P" wait "$d" inst A 800 > "$d/A.out" 2>&1
check "8 the take goes through a stale temporary file of the note" has "$d/A.out" "taken A"
check "8 ... and the leftover is gone" test ! -e "$d/inst.owner.owner.tmp"
check "8 the log alternates enter and exit" alternates "$d/log"
"$P" stale "$d" > "$d/stale.out" 2>&1
check "8 a stale snapshot and journal temporary files are removed by the next write" has "$d/stale.out" "stale ok"

rm -rf "$root"
if [ "$fails" -eq 0 ]; then say "lock proof: all passed"; else say "lock proof: $fails failed"; exit 1; fi
