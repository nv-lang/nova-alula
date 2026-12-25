#!/bin/bash
# proof.sh - the proof of the conditional admission of a send between real processes (design 0.36, section 4; E1).
#
# Why: the right to send is given to one process and only after the intention and the admission are on the disk
# (src/durable/admit.nv). The unit tests write the states of the journal by hand; here real processes leave them:
#   1. killed with the permission in hand, before the send: the journal holds `intend`, `admit` and no result — the next
#      process reads `unknown`, sends nothing; with a whole last line too;
#   2. killed after the send, before the result is recorded: the send took place once; the next process reads `unknown`
#      and does not repeat it (a repeat would be a second irreversible effect);
#   3. a lost reply: recorded as `lost`, the next process learns it and does not send again — it reconciles instead;
#   4. the owner is stopped (SIGSTOP) with the permission in hand: the others are refused all along; continued, it sends
#      once and records the result; the next reads it;
#   5. six processes ask for one send at the same time: exactly one send, one journal of three lines;
#   6. the same id with another body is a conflict between processes too: nothing is sent;
#   7. a journal torn by a stop is repaired, and the send goes on once;
#   8. a journal that is not the protocol is refused by every process: nothing is sent.
# Run: sh proof.sh <the built admit_probe>        (built from probes/admit_probe/main.nv; needs `nova` in PATH)
set -u
P=${1:?pass the built admit_probe}
P=$(cd "$(dirname "$P")" && pwd)/$(basename "$P")
root=$(mktemp -d /tmp/admit-proof.XXXXXX)
fails=0

say() { printf '%s\n' "$*"; }
test -x "$P" || { say "the program is not there: $P"; exit 2; }
check() { # check <name> <condition...>
    local name=$1; shift
    if "$@"; then say "PASS $name"; else say "FAIL $name"; fails=$((fails + 1)); fi
}
has() { test -e "$1" && grep -q "$2" "$1"; }
lacks() { test -e "$1" && ! grep -q "$2" "$1"; }
# the file has exactly this text (byte for byte: a command substitution would drop the final end of line)
is_text() { printf "%s" "$2" | cmp -s - "$1"; }
wait_for() { # wait_for <file> <text> <tenths of a second>
    local i=0
    while [ "$i" -lt "$3" ] && ! has "$1" "$2"; do i=$((i + 1)); sleep 0.1; done
    has "$1" "$2"
}
journal() { cat "$1/inst.journal" 2>/dev/null; }
sends() { cat "$1/sent" 2>/dev/null | grep -c x; }

# ---- 1. killed before the send ----------------------------------------------------------------------------------
d=$root/before; mkdir -p "$d"
"$P" ask "$d" i1 the-body A die-before > "$d/A.out" 2>&1
rc=$?
check "1 the process was killed" test "$rc" -eq 137
check "1 the journal: the intention and the admission, no result" is_text "$d/inst.journal" "intend i1
admit i1
"
"$P" ask "$d" i1 the-body B send > "$d/B.out" 2>&1
check "1 the next process reads unknown (a whole last line)" has "$d/B.out" "unknown"
check "1 ... and sends nothing" test "$(sends "$d")" -eq 0
check "1 the journal is not touched" is_text "$d/inst.journal" "intend i1
admit i1
"
check "1 no note of the owner is left" test ! -e "$d/inst.owner"

# ---- 2. killed after the send, before the result ----------------------------------------------------------------
d=$root/after; mkdir -p "$d"
"$P" ask "$d" i1 the-body A die-after > "$d/A.out" 2>&1
rc=$?
check "2 the process was killed" test "$rc" -eq 137
check "2 the send took place once" test "$(sends "$d")" -eq 1
"$P" ask "$d" i1 the-body B send > "$d/B.out" 2>&1
check "2 the next process reads unknown" has "$d/B.out" "unknown"
check "2 ... and does not repeat the send" test "$(sends "$d")" -eq 1
check "2 the journal: no result" is_text "$d/inst.journal" "intend i1
admit i1
"

# ---- 3. a lost reply ---------------------------------------------------------------------------------------------
d=$root/lost; mkdir -p "$d"
"$P" ask "$d" i1 the-body A lose timeout > "$d/A.out" 2>&1
check "3 the send was made and settled as lost" has "$d/A.out" "sent lose timeout recorded=true"
"$P" ask "$d" i1 the-body B send > "$d/B.out" 2>&1
check "3 the next process learns that the reply was lost" has "$d/B.out" "already lost timeout"
check "3 ... not a refusal and not a success" bash -c "! grep -q 'already refused\|already applied' '$d/B.out'"
check "3 ... and does not send again" test "$(sends "$d")" -eq 1
"$P" ask "$d" i2 the-body A refuse no > "$d/C.out" 2>&1
"$P" ask "$d" i2 the-body B send > "$d/D.out" 2>&1
check "3 a refusal is its own recorded result" has "$d/D.out" "already refused no"
check "3 ... and is not repeated either" test "$(sends "$d")" -eq 2

# ---- 4. the owner is stopped with the permission in hand ----------------------------------------------------------
d=$root/hold; mkdir -p "$d"
"$P" ask "$d" i1 the-body A hold > "$d/A.out" 2>&1 &
pa=$!
check "4 the owner holds the permission" wait_for "$d/A.out" "holding" 50
"$P" ask "$d" i1 the-body B send > "$d/B.out" 2>&1
"$P" ask "$d" i1 the-body C send > "$d/C.out" 2>&1
check "4 the others are refused while the owner is stopped" bash -c "grep -q 'not taken $pa' '$d/B.out' && grep -q 'not taken $pa' '$d/C.out'"
check "4 nothing was sent meanwhile" test "$(sends "$d")" -eq 0
check "4 the journal: the admission is on the disk, no result yet" is_text "$d/inst.journal" "intend i1
admit i1
"
kill -CONT "$pa"; wait "$pa"
check "4 continued, the owner sent once and recorded the result" has "$d/A.out" "sent hold ok recorded=true"
check "4 the journal is whole" is_text "$d/inst.journal" "intend i1
admit i1
done i1 applied ok
"
"$P" ask "$d" i1 the-body D send > "$d/D.out" 2>&1
check "4 the next reads the recorded result" has "$d/D.out" "already applied ok"
check "4 one send in all" test "$(sends "$d")" -eq 1

# ---- 5. six processes ask at the same time -------------------------------------------------------------------------
d=$root/race; mkdir -p "$d"
for i in 1 2 3 4 5 6; do "$P" ask "$d" i1 the-body "T$i" send > "$d/T$i.out" 2>&1 & done
wait
ok=0; other=0
for i in 1 2 3 4 5 6; do
    if has "$d/T$i.out" "sent send ok"; then ok=$((ok + 1)); fi
    if has "$d/T$i.out" "already applied ok" || has "$d/T$i.out" "not taken"; then other=$((other + 1)); fi
done
check "5 exactly one of the six sent" test "$ok" -eq 1
check "5 the others read the result or were refused the lock" test "$other" -eq 5
check "5 none of them saw an unknown, a conflict or an error" bash -c "! grep -l 'unknown\|conflict\|error' '$d'/T*.out"
check "5 the transport has one line" test "$(sends "$d")" -eq 1
check "5 the journal is one of three lines" is_text "$d/inst.journal" "intend i1
admit i1
done i1 applied ok
"

# ---- 6. the same id with another body ------------------------------------------------------------------------------
d=$root/conflict; mkdir -p "$d"
"$P" ask "$d" i1 the-body A send > "$d/A.out" 2>&1
"$P" ask "$d" i1 another-body B send > "$d/B.out" 2>&1
check "6 a conflict between processes" has "$d/B.out" "conflict"
check "6 nothing was sent for the other body" test "$(sends "$d")" -eq 1
# the same body by another token is the same intention: its recorded result
"$P" ask "$d" i1 the-body C send > "$d/C.out" 2>&1
check "6 the same body by another process is the recorded result" has "$d/C.out" "already applied ok"

# ---- 7. a journal torn by a stop -----------------------------------------------------------------------------------
d=$root/torn; mkdir -p "$d"
printf 'intend i1\nadmit i1\ndone i1 applied o' > "$d/inst.journal"
printf 'the-body' > "$d/inst.i1.body"
"$P" ask "$d" i1 the-body A send > "$d/A.out" 2>&1
check "7 a torn result line is not taken as recorded: unknown" has "$d/A.out" "unknown"
check "7 the torn tail is repaired" is_text "$d/inst.journal" "intend i1
admit i1
"
printf 'intend i2\nadm' > "$d/inst.journal"
printf 'the-body' > "$d/inst.i2.body"
"$P" ask "$d" i2 the-body A send > "$d/B.out" 2>&1
check "7 a torn admission is no admission: the send goes on, once" has "$d/B.out" "sent send ok recorded=true"

# ---- 8. a journal that is not the protocol --------------------------------------------------------------------------
d=$root/forged; mkdir -p "$d"
printf 'intend i1\nforged i1\n' > "$d/inst.journal"
printf 'the-body' > "$d/inst.i1.body"
"$P" ask "$d" i1 the-body A send > "$d/A.out" 2>&1
check "8 a forged line is refused" has "$d/A.out" "error journal"
check "8 ... and nothing is sent" test "$(sends "$d")" -eq 0
check "8 the journal is left as it was" is_text "$d/inst.journal" "intend i1
forged i1
"

rm -rf "$root"
if [ "$fails" -eq 0 ]; then say "admit proof: all passed"; else say "admit proof: $fails failed"; exit 1; fi
