#!/bin/bash
# proof.sh - the standard executor on the machine of the CI poll, on real processes (design 0.36, sections 3 and 4; E1).
#
# Why: a step is saved atomically or not at all, and the right to send belongs to one process. The executor of main.nv
# holds the lock of the instance, commits through the engine over the files (engine_disk.nv), and makes every send inside
# `Link.send` under the admission of the owner (admit.nv). Here real processes are killed between the steps of that
# protocol, and the proof reads what the next run does. The observations: the count of the real calls of the ci provider
# (`<dir>/ci-calls`), the admission journal, and — against the direct run — the journal of the engine and the snapshot.
#   1. a direct run: pending, a real timer, passed, Done; two calls of ci; every intention recorded;
#   2. killed after the result was recorded and before it was fed: the next run resumes, feeds the recorded answer, does
#      not call the provider again, finishes;
#   3. killed after the provider answered and before the result was recorded: unknown, nothing repeated; only the lookup
#      of the provider lets the run go on, and its answer is a line of the journal (`resolved`), no second call;
#   4. killed before the provider was called: unknown, nothing repeated; a lookup that holds nothing is no answer;
#   5. a lost reply: recorded as lost, not repeated, settled by the lookup of that call;
#   6. two executors: the second is refused by the lock while the first waits on the timer;
#   7. the timer: killed after the sleep, before the record; the lookup answers when the due moment passed;
#   8. the lookup is bound to the key of the intention: killed before ci was called for ci-2, the call made for ci-1 is
#      not its answer — the instance waits;
#   9. killed after ci answered ci-2 and before the record: the lookup by the key of ci-2 lets it go on;
#  10. killed after the lookup answered, before the line of resolution: the next resume looks the provider up again;
#  11. killed after the line of resolution, before the feeding: the next resume feeds the recorded resolution — no
#      lookup, no call;
#  12. the runs with the kills end as the direct run does: the same journal of the engine by the codes of its events in
#      order and the same snapshot (the trace, the times and the numbers of the steps normalised: a resume is a step of
#      its own), and the same number of the real calls.
#  13. the ci provider over HTTP (a configuration of the instance): the whole machine ends as with the file provider;
#  14. a 502 of the check is a refusal that names the status, the machine ends in its error state;
#  15. a connection closed without an answer is a loss; the lookup asks the status of that call by its number, the
#      answer is written with the status as its evidence, and the lost check is not asked again;
#  16. the secret is sent to the server and is in no file of the instance;
#  17. an answer of several words over HTTP goes whole into the file of the answer, and the journal holds one word;
#  18. the real timer: the alarm is another process, the term is a line of the journal; killed, the executor leaves the
#      alarm running, it answers at the moment of the term, and the resume settles the wait by the same term;
#  19. before the term, a fire of another generation is not the answer of the wait: the run stops, the journal decides
#      nothing by it;
#  20. a cancelled wait is a resolution by refusal: its late answer, and a second one, change nothing;
#  22. the right withdrawn between the admission and the call: nothing goes out, neither the call nor the lookup;
#  23. the secret withdrawn during the wait on the timer: the next call is a recorded refusal, the machine ends in Errored;
#  24. the executor killed with the request on the way: the resume asks the status of that call, the check is asked once;
#  21. two executors over two folders: two instances of one machine run at once, each over its own timer, journal and calls.
# Run: bash proof.sh <the built executor_probe>     (built from probes/executor_probe/main.nv; needs bash for the
#      process substitutions, and the kit of probes/standard-executor beside it)
set -u
P=${1:?pass the built executor_probe}
P=$(cd "$(dirname "$P")" && pwd)/$(basename "$P")
kit=$(cd "$(dirname "$0")/../standard-executor" && pwd)
root=$(mktemp -d /tmp/executor-proof.XXXXXX); export root
fails=0

say() { printf '%s\n' "$*"; }
test -x "$P" || { say "the program is not there: $P"; exit 2; }
check() { # check <name> <condition...>
    local name=$1; shift
    if "$@"; then say "PASS $name"; else say "FAIL $name"; fails=$((fails + 1)); fi
}
has() { test -e "$1" && grep -q "$2" "$1"; }
lacks() { test -e "$1" && ! grep -q "$2" "$1"; }
n_calls() { echo "$(cat "$1/ci-calls" 2>/dev/null || echo 0)"; }
export d
calls_are() { test "$(n_calls "$d")" -eq "$1"; }       # the folder of the instance is in $d
# the admission journal, exactly
# `due <id> AT GEN`: the due moment is the clock, the generation is the pid of the executor that armed the wait and the moment.
journal() { sed -E -e 's/^(due [A-Za-z0-9_-]+) [0-9]+ [0-9-]+$/\1 AT GEN/' -e 's/^(resolved [A-Za-z0-9_-]+ applied elapsed due=)[0-9]+$/\1AT/' "$1/inst.journal" | cmp -s - <(printf '%s' "$2"); }
# a file of the engine, normalised. The trace is "t<the start moment>-inst"; every line carries the time; and a resume is
# a step of the engine of its own (the number of the step that died, `engine_resumed`), so after a resume every later step
# and every cause carry a number one greater than in the direct run. All four are normalised; the codes of the events in
# their order, the states, the requests and the machine state are compared as they are.
norm_file() {
    sed -e 's/t[0-9]*-inst/T-inst/g' -e 's/"at":[0-9]*/"at":0/g' -e 's/"step":"[0-9]*"/"step":0/g' \
        -e 's/"step":[0-9]*/"step":0/g' -e 's/"cause":"\([a-z]*\)-[0-9]*"/"cause":"\1-0"/g' \
        -e 's/"event_counter":[0-9]*/"event_counter":0/g' -e 's/"final_step":[0-9]*/"final_step":0/g' \
        -e 's/\\"step\\":[0-9]*/\\"step\\":0/g' -e 's/\\"event_counter\\":[0-9]*/\\"event_counter\\":0/g' \
        -e 's/\\"final_step\\":[0-9]*/\\"final_step\\":0/g' "$1" | grep -v '"engine_resumed"'
}
# the end of the machine in the snapshot, read without decoding the JSON: the state, the final answer, the closed intentions
ends_done() { # ends_done <folder>
    grep -qF 'state\":\"Done\"' "$1/inst.snapshot" && grep -qF 'final_text\":\"passed\"' "$1/inst.snapshot" && grep -qF 'closed\":[\"ci-1\"' "$1/inst.snapshot"
}
# Exactly the lines of the resumes are taken out: one `engine_resumed` line per resume and nothing else, and the direct
# run has none. A filter that took more would hide a real difference.
same_run() { # same_run <direct folder> <resumed folder>
    for f in inst.events inst.snapshot; do
        if ! cmp -s <(norm_file "$1/$f") <(norm_file "$2/$f"); then return 1; fi
    done
    for f in inst.events inst.snapshot; do
        local total kept resumes direct
        total=$(grep -c '' "$2/$f"); kept=$(norm_file "$2/$f" | grep -c ''); resumes=$(grep -c '"engine_resumed"' "$2/$f")
        direct=$(grep -c '"engine_resumed"' "$1/$f")
        if [ $((total - kept)) -ne "$resumes" ] || [ "$direct" -ne 0 ]; then return 1; fi
    done
    # the calls of the check: the counter of the instance, or — over HTTP — the number given by the proof (the hits of the server)
    test "$(n_calls "$1")" = "${3:-$(n_calls "$2")}"
}
# new <name> <interval ms>: a folder of an instance with the answers of ci
new() { d=$root/$1; export d; mkdir -p "$d"; printf 'pending\npassed\n' > "$d/ci-answers"; echo "{\"revision\":\"abc\",\"interval_ms\":$2}" > "$d/input.json"; }
run() { ("$P" run "$d" "$kit/poll.alula.md" "$kit/registry.md" "$d/input.json" "$1" > "$d/$1.out" 2>&1); }

# ---- 1. a direct run ----------------------------------------------------------------------------------------------
new direct 200
t0=$(date +%s%N); run r1; t1=$(date +%s%N)
check "1 the machine ends in Done" has "$d/r1.out" "finished Done"
check "1 ci was called twice: pending, then passed" bash -c "grep -q 'ci call 1 pending' '$d/r1.out' && grep -q 'ci call 2 passed' '$d/r1.out'"
check "1 the timer really waited the interval" test $(( (t1 - t0) / 1000000 )) -ge 200
check "1 every intention is intended, admitted and recorded" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
done timer-1 applied elapsed
intend ci-2
admit ci-2
done ci-2 applied passed
"
check "1 the snapshot of the end is on the disk" test -s "$d/inst.snapshot"
check "1 ci was called twice" calls_are 2

# ---- 2. killed after the record, before the feeding -----------------------------------------------------------------
new settle 200
echo ci-1 > "$d/kill-after-settle"
run r1
check "2 the process was killed after the record" has "$d/r1.out" "killed after-settle ci-1"
check "2 ... and the result is on the disk" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
"
check "2 one call of ci so far" calls_are 1
rm "$d/kill-after-settle"; run r2
check "2 the next run resumes" has "$d/r2.out" "resumed"
check "2 ... feeds the recorded answer, the provider is not called again" bash -c "grep -q 'recorded ci-1: applied pending, fed again' '$d/r2.out' && ! grep -q 'ci call 1 ' '$d/r2.out'"
check "2 ... and finishes" has "$d/r2.out" "finished Done"
check "2 ci was called twice in all: no repeat" calls_are 2

# ---- 3. killed after the provider answered, before the record -------------------------------------------------------
new provider 200
echo ci-1 > "$d/kill-after-provider"
run r1
check "3 the process was killed after the provider answered" bash -c "grep -q 'ci call 1 pending' '$d/r1.out' && grep -q 'killed after-provider ci-1' '$d/r1.out'"
check "3 ... the result is NOT on the disk" journal "$d" "intend ci-1
admit ci-1
"
run r2
check "3 the next run reads unknown and sends nothing" bash -c "grep -q 'unknown ci-1: admitted, no result recorded' '$d/r2.out' && grep -q 'stopped: the outcome of a request is unknown' '$d/r2.out'"
check "3 nothing was repeated" calls_are 1
check "3 the journal is not touched" journal "$d" "intend ci-1
admit ci-1
"
: > "$d/reconcile"; run r3
check "3 the lookup of the provider lets it go on: the resolution is a line of the journal" has "$d/r3.out" "resolved ci-1 by call=1"
check "3 ... without a second call for ci-1" bash -c "grep -q 'ci call 2 passed' '$d/r3.out'"
check "3 ... and the machine ends" has "$d/r3.out" "finished Done"
check "3 two calls in all" calls_are 2
check "3 the journal names by what it was settled" journal "$d" "intend ci-1
admit ci-1
resolved ci-1 applied pending call=1
intend timer-1
admit timer-1
due timer-1 AT GEN
done timer-1 applied elapsed
intend ci-2
admit ci-2
done ci-2 applied passed
"

# ---- 4. killed before the provider was called -----------------------------------------------------------------------
new before 200
echo ci-1 > "$d/kill-before-provider"
run r1
check "4 the process was killed before any call" has "$d/r1.out" "killed before-provider ci-1"
check "4 no call was made" calls_are 0
run r2
check "4 unknown; nothing is sent" has "$d/r2.out" "unknown ci-1"
check "4 ... really nothing" calls_are 0
: > "$d/reconcile"; run r3
check "4 a lookup that holds nothing is no answer: the instance waits" bash -c "! grep -q 'resolved' '$d/r3.out' && ! grep -q 'ci lookup ci-1' '$d/r3.out' && ! grep -q 'finished' '$d/r3.out'"
check "4 ... and still nothing was sent" calls_are 0

# ---- 5. a lost reply -----------------------------------------------------------------------------------------------
new lost 200
: > "$d/ci-lost-once"
run r1
check "5 the lost reply is recorded as lost" has "$d/r1.out" "lost ci-1: call=1"
check "5 the journal names the call that lost its reply" journal "$d" "intend ci-1
admit ci-1
done ci-1 lost call=1
"
run r2
check "5 the next run does not repeat it without a lookup" bash -c "grep -q 'unknown ci-1: lost' '$d/r2.out' && ! grep -q 'finished' '$d/r2.out'"
check "5 ... one call so far" calls_are 1
: > "$d/reconcile"; run r3
check "5 settled by the lookup of that call: the resolution stands beside the lost result" has "$d/r3.out" "resolved ci-1 by call=1"
check "5 ... to the end, two calls in all" bash -c "grep -q 'finished Done' '$d/r3.out' && test \"$(n_calls $d)\" -eq 2"
check "5 the journal keeps the lost result and names the resolution" journal "$d" "intend ci-1
admit ci-1
done ci-1 lost call=1
resolved ci-1 applied pending call=1
intend timer-1
admit timer-1
due timer-1 AT GEN
done timer-1 applied elapsed
intend ci-2
admit ci-2
done ci-2 applied passed
"

# ---- 6. two executors ----------------------------------------------------------------------------------------------
new two 4000
"$P" run "$d" "$kit/poll.alula.md" "$kit/registry.md" "$d/input.json" long > "$d/long.out" 2>&1 &   # the process itself: $! is its pid
pl=$!
i=0; while [ "$i" -lt 60 ] && ! has "$d/long.out" "timer call"; do i=$((i + 1)); sleep 0.1; done
check "6 the first executor is inside, waiting on the timer" has "$d/long.out" "timer call timer-1: due"
run second
check "6 the second is refused by the lock of the instance" has "$d/second.out" "busy pid=$pl"
check "6 ... and sent nothing" calls_are 1
wait "$pl"
check "6 the first finishes" has "$d/long.out" "finished Done"
run third
check "6 after the end the lock is free" lacks "$d/third.out" "busy"

# ---- 7. the timer: killed after the sleep, before the record ---------------------------------------------------------
new timer 200
echo timer-1 > "$d/kill-after-provider"
run r1
check "7 the process was killed after the sleep" bash -c "grep -q 'timer fired timer-1' '$d/r1.out' && grep -q 'killed after-provider timer-1' '$d/r1.out'"
check "7 ... the result is not on the disk" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
"
: > "$d/reconcile"; sleep 0.4; run r2
check "7 the lookup of the timer answers when the due moment passed" bash -c "grep -q 'timer lookup timer-1: due [0-9]*, the time passed' '$d/r2.out' && grep -q 'finished Done' '$d/r2.out'"
check "7 ci was called twice in all" calls_are 2

# ---- 8. the lookup is bound to the key of the intention ----------------------------------------------------------------
new key 200
echo ci-2 > "$d/kill-before-provider"
run r1
check "8 ci was called once — for ci-1; ci-2 was ordered and not called" bash -c "grep -q 'ci call 1 pending' '$d/r1.out' && grep -q 'ordered ci-2' '$d/r1.out' && grep -q 'killed before-provider ci-2' '$d/r1.out'"
check "8 one call so far" calls_are 1
check "8 no key of ci-2 is recorded" test ! -e "$d/ci-call-ci-2"
: > "$d/reconcile"; run r2
check "8 with the lookup on, the call of ci-1 is not the answer of ci-2: the instance waits" bash -c "grep -q 'unknown ci-2' '$d/r2.out' && ! grep -q 'resolved' '$d/r2.out' && ! grep -q 'ci lookup ci-2' '$d/r2.out' && ! grep -q 'finished' '$d/r2.out'"
check "8 ... and nothing was sent" calls_are 1
check "8 the admission journal is not touched" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
done timer-1 applied elapsed
intend ci-2
admit ci-2
"

# ---- 9. killed after ci answered ci-2, before the record --------------------------------------------------------------
new key2 200
echo ci-2 > "$d/kill-after-provider"
run r1
check "9 ci answered ci-2 and the process was killed before the record" bash -c "grep -q 'ci call 2 passed' '$d/r1.out' && grep -q 'killed after-provider ci-2' '$d/r1.out'"
check "9 the key of ci-2 is on the disk: call 2" bash -c "test \"\$(cat $d/ci-call-ci-2)\" -eq 2"
run r2
check "9 without the lookup: unknown, nothing repeated" bash -c "grep -q 'unknown ci-2' '$d/r2.out' && test \"$(n_calls $d)\" -eq 2"
: > "$d/reconcile"; run r3
check "9 the lookup by the key of ci-2 lets it go on" has "$d/r3.out" "resolved ci-2 by call=2"
check "9 ... to the end, without a third call" bash -c "grep -q 'finished Done' '$d/r3.out' && test \"$(n_calls $d)\" -eq 2"

# ---- 10. killed after the lookup answered, before the line of resolution --------------------------------------------
new afterlookup 200
echo ci-1 > "$d/kill-after-provider"
: > "$d/reconcile"; echo ci-1 > "$d/kill-after-lookup"
run r1
run r2
check "10 the lookup had answered, the line was not written: the process was killed" has "$d/r2.out" "killed after-lookup ci-1"
check "10 ... and the journal holds no resolution" journal "$d" "intend ci-1
admit ci-1
"
rm "$d/kill-after-lookup"; run r3
check "10 the next resume looks the provider up again and settles it" bash -c "grep -q 'ci lookup ci-1: call 1 pending' '$d/r3.out' && grep -q 'resolved ci-1 by call=1' '$d/r3.out' && grep -q 'finished Done' '$d/r3.out'"
check "10 ... without a second call for ci-1" calls_are 2

# ---- 11. killed after the line of resolution, before the feeding ------------------------------------------------------
new afterresolved 200
echo ci-1 > "$d/kill-after-provider"
: > "$d/reconcile"; echo ci-1 > "$d/kill-after-resolved"
run r1
run r2
check "11 the resolution is on the disk, the process was killed before the feeding" has "$d/r2.out" "killed after-resolved ci-1"
check "11 the journal holds the resolution and nothing after it" journal "$d" "intend ci-1
admit ci-1
resolved ci-1 applied pending call=1
"
run r3
check "11 the next resume feeds the recorded resolution: no lookup, no call" bash -c "grep -q 'recorded ci-1: applied pending, fed again' '$d/r3.out' && ! grep -q 'ci lookup' '$d/r3.out' && ! grep -q 'ci call 1 ' '$d/r3.out' && grep -q 'finished Done' '$d/r3.out'"

# ---- 12. the runs with the kills against the direct run (section 4) --------------------------------------------------
check "12 killed after the provider answered: the same end as the direct run" same_run "$root/direct" "$root/afterresolved"
check "12 ... killed after the record" same_run "$root/direct" "$root/settle"
check "12 ... a lost reply settled by the lookup" same_run "$root/direct" "$root/lost"
check "12 ... the timer killed after the sleep" same_run "$root/direct" "$root/timer"

# ---- 13–16. the ci provider over HTTP ---------------------------------------------------------------------------------
# The configuration of the instance (`<dir>/executor.toml`) names the one origin, the routes and the file of the secret;
# the server is the stand-in of CI (probes/http_probe/server.py), and its answers are the lines of a file, one per call.
server=$(cd "$(dirname "$0")/../http_probe" && pwd)/server.py
python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])' > "$root/port"
port=$(cat "$root/port")
printf 's3cr3t-token-of-the-proof\n' > "$root/token"
python3 "$server" "$port" "$root/hits" "$root/answers" &
ps=$!
trap 'kill $ps 2>/dev/null' EXIT
i=0; while [ "$i" -lt 50 ] && ! (exec 3<>/dev/tcp/127.0.0.1/$port) 2>/dev/null; do i=$((i + 1)); sleep 0.1; done
check "13 the server of the proof is up" bash -c "exec 3<>/dev/tcp/127.0.0.1/$port"
# http <name> <answers...>: a folder of an instance configured for the ci provider over HTTP
http() { # http <name> <answers as one string with \n>
    new "$1" 200
    printf '[ci]\norigin = "http://127.0.0.1:%s"\nroute = "/build/{revision}?key={key}"\nstatus_route = "/status/{key}"\ntoken_file = "%s"\n' "$port" "$root/token" > "$d/executor.toml"
    printf "$2" > "$root/answers"
    : > "$root/hits"; : > "$root/hits.keys"; rm -f "$root/hits.status"
}
builds() { echo "$(grep -c 'GET /build/' "$root/hits" 2>/dev/null)"; }   # the checks the server got (exported: used inside bash -c)
export -f builds

http httpdirect 'pending\npassed\n'
run r1
check "13 over HTTP: pending, the timer, passed, Done" has "$d/r1.out" "finished Done"
check "13 ... two requests of the check, each answered by its status" bash -c "grep -q 'ci http call 1: status=200' '$d/r1.out' && grep -q 'ci http call 2: status=200' '$d/r1.out'"
check "13 ... and the route names the revision asked" bash -c "test \"\$(grep -c 'GET /build/abc' '$root/hits')\" -eq 2"
check "13 every intention is intended, admitted and recorded" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
done timer-1 applied elapsed
intend ci-2
admit ci-2
done ci-2 applied passed
"
check "13 the same end as the direct run with the file provider" same_run "$root/direct" "$d" "$(builds)"

http httprefused '502\n'
run r1
check "14 a 502 of the check is a refusal that names the status" journal "$d" "intend ci-1
admit ci-1
done ci-1 refused status=502
"
check "14 ... and the machine ends in its error state, the check asked once" bash -c "grep -q 'finished Errored' '$d/r1.out' && test \"\$(builds)\" -eq 1"

http httplost 'CLOSE\npassed\n'
: > "$d/reconcile"
run r1
check "15 a connection closed without an answer is a loss, not a refusal" journal "$d" "intend ci-1
admit ci-1
done ci-1 lost closed
"
check "15 ... and the run stopped" has "$d/r1.out" "stopped: the outcome of a request is unknown"
run r2
check "15 the lookup asks the status by the key of that call" bash -c "grep -q 'ci http lookup ci-1: /status/' '$d/r2.out' && grep -q 'ci http lookup ci-1: status=200' '$d/r2.out'"
check "15 ... and the resolution is written with the status as its evidence" journal "$d" "intend ci-1
admit ci-1
done ci-1 lost closed
resolved ci-1 applied passed status=200
"
# The status says what the check came to, so the machine needs no timer and no second check: the end is the same as in the
# direct run (Done with the answer of the check, the intention closed), by another way — and the lost check was not asked again.
check "15 ... to the end, and the lost check was not asked again" bash -c "grep -q 'finished Done' '$d/r2.out' && test \"\$(builds)\" -eq 1"
check "15 ... the same end as the direct run: Done, the answer of the check, the intention closed" ends_done "$root/direct" && check "15 ... (the resumed run)" ends_done "$d"

check "16 the secret went to the server and is in no file of the instance" bash -c "grep -q 'GET /build/abc?key=.* auth=yes' '$root/hits' && test \"\$(grep -l s3cr3t-token $d/* 2>/dev/null | grep -vc executor.toml)\" -eq 0"
check "16 ... not in the journal of the admission, of the engine, nor in the snapshot" bash -c "! grep -q s3cr3t '$d/inst.journal' '$d/inst.events' '$d/inst.snapshot'"
http httpwords 'pending with a note\npassed\n'
run r1
check "17 an answer of several words over HTTP goes whole into the file of the answer, the journal holds one word" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied file
"
check "17 ... the file holds the body as it came" bash -c "printf 'pending with a note' | cmp -s - '$d/inst.ci-1.answer'"
check "17 ... and the machine, not knowing such a status, ends in its error state" has "$d/r1.out" "finished Errored"
check "17 ... the same as the provider of files answers with several words" bash -c "test \"\$(builds)\" -eq 1"

gen() { sed -n "s/^due timer-1 [0-9]* \([0-9-]*\)$/\1/p" "$1/inst.journal"; }
export -f gen n_calls builds
# fires <folder>: the alarm answered — the file holds the generation of the wait (a forged file does not count)
fires() { i=0; while [ "$i" -lt 300 ] && [ "$(cat "$1/timer-fire-timer-1" 2>/dev/null)" != "$(gen "$1")" ]; do i=$((i + 1)); sleep 0.01; done; [ "$(cat "$1/timer-fire-timer-1" 2>/dev/null)" = "$(gen "$1")" ]; }

# ---- 21. two executors over two folders --------------------------------------------------------------------------
# The lock is per instance (per folder): two instances of one machine run under two executors at once, each over its own
# timer, its own journal and its own calls of ci; neither sees the other.
for x in a b; do new "two-$x" 600; done
"$P" run "$root/two-a" "$kit/poll.alula.md" "$kit/registry.md" "$root/two-a/input.json" pa > "$root/two-a/r1.out" 2>&1 &
pa=$!
"$P" run "$root/two-b" "$kit/poll.alula.md" "$kit/registry.md" "$root/two-b/input.json" pb > "$root/two-b/r1.out" 2>&1 &
pb=$!
wait $pa; wait $pb
for x in a b; do
    d=$root/two-$x
    export d
    check "21 the instance $x ran to its end under its own executor" bash -c "grep -q 'finished Done' '$d/r1.out' && test \"\$(n_calls '$d')\" -eq 2"
    check "21 ... with its own journal: ten lines, its own term" bash -c "test \"\$(grep -c '' '$d/inst.journal')\" -eq 10 && grep -q '^due timer-1 ' '$d/inst.journal'"
done
check "21 ... and the two terms are two waits" bash -c "test \"\$(gen '$root/two-a')\" != \"\$(gen '$root/two-b')\""

# ---- 25. the reconciliation over HTTP against the direct run (step 0; the condition of closing E1) -----------------
# A deterministic stand-in: the answer of a check is bound to the KEY of the request — the identifier of the instance
# and the id of the intention — and the status under that key is the same answer. The reply of the first check is lost
# on the way. The resumed run asks the status under the same key, is answered what the check said, and goes on.
# THE DIFFERENCES THAT ARE ALLOWED, named before any comparison (and each is checked apart, below):
#   1. technical marks: the trace, the times, the numbers of the steps (normalised by `norm_file`);
#   2. the resume: one `engine_resumed` line in each file of the engine, and nothing else taken out;
#   3. the loss and the reconciliation: in the journal of the admission `lost closed` and `resolved … applied pending`
#      stand where the direct run has `done … applied pending`;
#   4. one request of the status — the lookup — among the external effects.
# Everything else must be the same: the events of the engine in order, the snapshot, the two requests of the check,
# the key. The comparison is shown to fall on a substituted key, on a duplicated effect, on a changed answer — and a
# substituted key is shown to stop the resume itself, before anything is asked.
server4=$(cd "$(dirname "$0")/../http_probe" && pwd)/server.py
printf 'pending\npassed\n' > "$root/answers4"
# stand4 <tag> [<the number of the check on this stand whose reply is lost>]: a stand-in of its own on a free port, with
# its own hits and keys; the previous one is stopped. The direct run's stand loses nothing; a stand that is to lose
# starts fresh, so its first check is the one lost.
stand4() {
    [ -n "${ps4:-}" ] && kill "$ps4" 2>/dev/null
    local tag=$1 lost=${2:-}
    python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])' > "$root/port-$tag"
    port4=$(cat "$root/port-$tag")
    hits4f="$root/hits-$tag"
    : > "$hits4f"
    : > "$hits4f.keys"
    rm -f "$hits4f.status"
    python3 "$server4" "$port4" "$hits4f" "$root/answers4" $lost > "$root/server-$tag.log" 2>&1 &
    ps4=$!
    local i=0
    while [ "$i" -lt 50 ] && ! (exec 3<>/dev/tcp/127.0.0.1/$port4) 2>/dev/null; do i=$((i + 1)); sleep 0.1; done
}
export port4 hits4f
builds4() { grep -c 'GET /build/' "$hits4f"; }
lookups4() { grep -c 'GET /status/' "$hits4f"; }
hits4() { grep -c '' "$hits4f"; }
# keycheck <folder>: the key the first check went out with is the one on the disk, and it is the instance and the intention
keycheck() {
    local k
    k=$(sed -n 's/^ci key ci-1 \(.*\) fixed$/\1/p' "$1/r1.out")
    [ -n "$k" ] && [ "$k" = "$(cat "$1/ci-call-ci-1")" ] && [ "$k" = "$(cat "$1/inst.id")-ci-1" ]
}
# effects4: two checks, the one request of the status of the lookup, and nothing else
effects4() { [ "$(builds4)" -eq 2 ] && [ "$(lookups4)" -eq 1 ] && [ "$(hits4)" -eq 3 ]; }
# expect_fail <name> <condition...>: the comparison MUST fall here; a comparison that passes is the failure
expect_fail() { local name=$1; shift; if "$@"; then say "FAIL $name"; fails=$((fails + 1)); else say "PASS $name"; fi; }
export -f builds4 lookups4 hits4 keycheck effects4
# http25 <name>: an instance over the stand-in that is up; the key travels in the route and in the status route
http25() { new "$1" 200; printf '[ci]\norigin = "http://127.0.0.1:%s"\nroute = "/build/{revision}?key={key}"\nstatus_route = "/status/{key}"\n' "$port4" > "$d/executor.toml"; }
oldtrap=$(trap -p EXIT); trap 'kill $ps ${ps4:-} 2>/dev/null' EXIT

stand4 direct
http25 rec-httpdirect
run r1
iid=$(cat "$d/inst.id")
check "25 the direct run over HTTP: pending, the timer, passed, Done" has "$d/r1.out" "finished Done"
nkeys=$(cut -f1 "$hits4f.keys" | sort -u | wc -l)
check "25 ... two checks, each under its own key: the instance and the intention" test "$(builds4)" -eq 2 -a "$nkeys" -eq 2
check "25 ... the key of the first check is the instance and ci-1" keycheck "$d"
check "25 ... a new poll is a new key, even for the same revision" has "$d/r1.out" "ci http call 2 ci-2 /build/abc?key=${iid}-ci-2 key ${iid}-ci-2"
check "25 ... and no request of a status" bash -c "test \"$(lookups4)\" -eq 0"

stand4 lost 1
http25 rec-httplost
run r1
check "25 the reply of the first check is lost: recorded as lost, the run stops" journal "$d" "intend ci-1
admit ci-1
done ci-1 lost closed
"
check "25 ... the key of the lost check is on the disk, and is the instance and ci-1" keycheck "$d"
k1=$(cat "$d/ci-call-ci-1")
check "25 ... the provider holds the check under that same key" bash -c "grep -q '^${k1}	pending$' \"\$hits4f.keys\""
check "25 ... one request of the check went out in all so far" bash -c "test \"$(builds4)\" -eq 1"

# THE SUBSTITUTED KEY, BY THE RESUME ITSELF: another's key under the intention, then the resume — it must stop before
# anything is asked. (The review of step 0 reproduced the opposite: the foreign key was looked up and its answer fed.)
rm -rf "$root/rec-swapped"; cp -r "$d" "$root/rec-swapped"
printf '99999-12345-ci-1' > "$root/rec-swapped/ci-call-ci-1"
d=$root/rec-swapped; export d
: > "$d/reconcile"
run r2
check "25 a key of another instance under the intention: the resume stops BEFORE any request" bash -c "grep -q 'ci lookup ci-1: the key on the disk (99999-12345-ci-1) is not this instance' '$d/r2.out' && grep -q 'stopped: the outcome of a request is unknown' '$d/r2.out'"
check "25 ... nothing was asked of the stand-in for it" bash -c "test \"$(lookups4)\" -eq 0 && test \"$(builds4)\" -eq 1"
check "25 ... and the journal is not touched" journal "$d" "intend ci-1
admit ci-1
done ci-1 lost closed
"
d=$root/rec-httplost; export d

: > "$d/reconcile"
run r2
check "25 the lookup asks the status under the SAME key — not a number, not another instance's" has "$d/r2.out" "ci http lookup ci-1: /status/${k1}"
check "25 ... and is answered what the check said: pending, then the timer, then the second check, passed" journal "$d" "intend ci-1
admit ci-1
done ci-1 lost closed
resolved ci-1 applied pending status=200
intend timer-1
admit timer-1
due timer-1 AT GEN
done timer-1 applied elapsed
intend ci-2
admit ci-2
done ci-2 applied passed
"
check "25 ... the machine ends as the direct run does" has "$d/r2.out" "finished Done"
# THE COMPARISON: the snapshot, the journal of the engine, the external effects — apart from the allowed differences
check "25 the snapshot and the events of the engine are those of the direct run (differences 1–2 normalised, and only they)" same_run "$root/rec-httpdirect" "$d" "$(n_calls "$d")"
check "25 the external effects: two checks as in the direct run, and ONE request of the status (difference 4), nothing else" effects4
re=$(grep -c engine_resumed "$d/inst.events"); rd=$(grep -c engine_resumed "$root/rec-httpdirect/inst.events")
check "25 ... the events of the engine hold exactly one line of the resume (difference 2)" test "$re" -eq 1 -a "$rd" -eq 0
check "25 ... the journal of the admission differs by the loss and the reconciliation alone (difference 3)" bash -c "diff <(sed -e '/^due /d' '$root/rec-httpdirect/inst.journal') <(sed -e '/^due /d' -e '/^resolved ci-1/d' -e 's/^done ci-1 lost closed\$/done ci-1 applied pending/' '$d/inst.journal') > /dev/null"

# THE NEGATIVE CONTROLS: the comparison must fall on each of these
rm -rf "$root/rec-neg1" "$root/rec-neg2" "$root/rec-neg3"
cp -r "$d" "$root/rec-neg1"; cp -r "$d" "$root/rec-neg3"
printf 'someone-else-ci-1' > "$root/rec-neg1/ci-call-ci-1"
expect_fail "25 negative control: a SUBSTITUTED key on the disk does not pass the comparison" keycheck "$root/rec-neg1"
cp "$hits4f" "$root/hits-kept"
echo "GET /build/abc?key=once-more auth=yes" >> "$hits4f"
expect_fail "25 negative control: a DUPLICATED effect does not pass the comparison" effects4
cp "$root/hits-kept" "$hits4f"
sed -i 's/\\"final_text\\":\\"passed\\"/\\"final_text\\":\\"failed\\"/' "$root/rec-neg3/inst.snapshot"
expect_fail "25 negative control: a CHANGED answer does not pass the comparison" same_run "$root/rec-httpdirect" "$root/rec-neg3" 2
check "25 ... and the same snapshot, untouched, does pass (the controls are not vacuous)" same_run "$root/rec-httpdirect" "$d" "$(n_calls "$d")"

# ---- 25b. a failure of the LOOKUP is not a refusal of the request ----------------------------------------------------
stand4 lookupfail 1
http25 rec-lookupfail
run r1
k=$(cat "$d/ci-call-ci-1")
for forced in 503 401 403 EMPTY; do
    printf '%s\t%s\n' "$k" "$forced" > "$hits4f.status"
    : > "$d/reconcile"
    run "r2-$forced"
    check "25b a $forced of the status settles nothing: the run stays stopped" bash -c "grep -q 'a failure of the lookup (status=$forced)' '$d/r2-$forced.out' || grep -q 'an empty answer (status=200)' '$d/r2-$forced.out'"
    check "25b ... the run did not go on" has "$d/r2-$forced.out" "stopped: the outcome of a request is unknown"
    check "25b ... and the journal keeps the loss alone — no resolution by a failed lookup" journal "$d" "intend ci-1
admit ci-1
done ci-1 lost closed
"
done
rm -f "$hits4f.status"
run r3
check "25b ... the status that answers settles the wait at last" bash -c "grep -q 'resolved ci-1 by status=200' '$d/r3.out' && grep -q 'finished Done' '$d/r3.out'"

# ---- 25c. a crash between the key and the counter: a lost count, never a lost key ---------------------------------
stand4 afterkey
http25 rec-afterkey
echo ci-1 > "$d/kill-after-key"
run r1
check "25c the process was killed after the key was fixed, before the counter and the request" bash -c "grep -q 'killed after-key ci-1' '$d/r1.out' && test ! -s '$d/ci-calls'"
check "25c ... nothing was asked of the provider" bash -c "test \"$(builds4)\" -eq 0"
: > "$d/reconcile"
run r2
check "25c ... the lookup by that key finds the provider holding nothing: it settles nothing, the run stays stopped" bash -c "grep -q 'a failure of the lookup (status=404)' '$d/r2.out' && grep -q 'stopped: the outcome of a request is unknown' '$d/r2.out'"
check "25c ... the journal is not touched by it" journal "$d" "intend ci-1
admit ci-1
"
check "25c ... and the key survived, with the counter never written" keycheck "$d"

# ---- 25d. two instances with one local id `ci-1`: two keys, two checks ------------------------------------------
stand4 two 1
for x in a b; do http25 "rec-two-$x"; done
d=$root/rec-two-a; export d; run r1
d=$root/rec-two-b; export d; run r1
ia=$(cat "$root/rec-two-a/inst.id"); ib=$(cat "$root/rec-two-b/inst.id")
ka=$(cat "$root/rec-two-a/ci-call-ci-1"); kb=$(cat "$root/rec-two-b/ci-call-ci-1")
check "25d the two instances have two identifiers" test "$ia" != "$ib"
check "25d ... and so two keys under one local id" test "$ka" != "$kb"
d=$root/rec-two-a; export d
: > "$d/reconcile"
run r2
check "25d the first instance looks ITS key up — with the identifier of the first instance in it" has "$d/r2.out" "ci http lookup ci-1: /status/${ia}-ci-1"
check "25d ... and never the key of the second" lacks "$d/r2.out" "$kb"
check "25d ... the provider holds the two checks apart: the first is answered what ITS check said" journal "$d" "intend ci-1
admit ci-1
done ci-1 lost closed
resolved ci-1 applied pending status=200
intend timer-1
admit timer-1
due timer-1 AT GEN
done timer-1 applied elapsed
intend ci-2
admit ci-2
done ci-2 applied passed
"
d=$root/rec-two-b; export d
check "25d ... and the second instance ran to its end by its own first answer" has "$d/r1.out" "finished Done"

# ---- 25e. the identity of the instance is not confirmed: nothing is asked ----------------------------------------
stand4 noidentity
http25 rec-noidentity
mkdir "$d/inst.id.instance.tmp"        # the temporary of the whole write cannot be a file: the identity is not written
run r1
check "25e the identity of the instance is not confirmed: the run says so and stops" bash -c "grep -q 'the identifier of the instance is not confirmed' '$d/r1.out' && test ! -e '$d/inst.id'"
check "25e ... nothing is asked of the provider" bash -c "test \"$(builds4)\" -eq 0"
check "25e ... and the journal keeps the admission without a result: the next resume reads Unknown" journal "$d" "intend ci-1
admit ci-1
"
kill "$ps4" 2>/dev/null
trap 'kill $ps 2>/dev/null' EXIT

# ---- 18–20. the real timer: another process, the term in the journal ------------------------------------------------
# The timer is the same program in the role `alarm`: the executor writes the term (the absolute due moment and the
# generation of the wait) into the admission journal, starts the alarm and waits for it. Killed, the executor leaves the
# alarm running; it answers at the moment of the term by a file holding the generation.
armed() { new "$1" 1000; echo timer-1 > "$d/kill-after-arm"; run r1; check "18 the process was killed after the term was written and the alarm started" bash -c "grep -q 'timer call timer-1: due' '$d/r1.out' && grep -q 'killed after-arm timer-1' '$d/r1.out'"; }
armed overdue
check "18 the alarm outlives the executor and answers at the moment of the term" fires "$d"
check "18 ... with the generation of the wait it was started for" bash -c "test \"\$(cat '$d/timer-fire-timer-1')\" = \"\$(gen '$d')\""
: > "$d/reconcile"
run r2
check "18 the term is the same after the restart: the resume looks it up and settles the wait by it" bash -c "grep -q 'timer lookup timer-1: due, the time passed\|timer lookup timer-1: due [0-9]*, the time passed' '$d/r2.out' && grep -q 'resolved timer-1 by due=' '$d/r2.out'"
check "18 ... one term, one resolution, and the machine ends" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
resolved timer-1 applied elapsed due=AT
intend ci-2
admit ci-2
done ci-2 applied passed
"
check "18 ... to the end, by the same steps as the direct run" bash -c "grep -q 'finished Done' '$d/r2.out' && test \"\$(n_calls '$d')\" -eq 2"

# the descriptor of the lock is not inherited by the alarm: with the alarm alive after the kill of the executor, another
# process takes the instance at once — long before the term (the review of 9c24a91: to stop the parent only)
armed inherit
check "fd the alarm is alive after the executor was killed" bash -c "pgrep -f '$P alarm $d timer-1' > /dev/null"
"$P" run "$d" "$kit/poll.alula.md" "$kit/registry.md" "$d/input.json" another > "$d/r2.out" 2>&1 &
ip=$!
sleep 0.2
check "fd ... and another process takes the instance at once, long before the term" bash -c "grep -q 'resumed step' '$d/r2.out' && ! grep -q 'busy pid=' '$d/r2.out'"
kill -9 $ip 2>/dev/null; wait $ip 2>/dev/null
run r3
check "fd ... the alarm still answers at the moment of its term" fires "$d"

armed othergen
printf '7' > "$d/timer-fire-timer-1"      # before the term, a fire of another generation is put under the intention
: > "$d/reconcile"
run r2
check "19 before the term, a fire of another generation is not the answer of the wait: the run stops" bash -c "grep -q 'a stale event — the fire is of the wait 7' '$d/r2.out' && grep -q 'stopped: the outcome of a request is unknown' '$d/r2.out'"
check "19 ... the journal decides nothing by it" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
"
fires "$d"
run r3
check "19 the alarm's own fire, with the generation of the wait, or the term itself, settles it" bash -c "test \"\$(cat '$d/timer-fire-timer-1')\" = \"\$(gen '$d')\" && grep -q 'resolved timer-1 by due=' '$d/r3.out' && grep -q 'finished Done' '$d/r3.out'"

# the same after the term: a stale event is not made right by the clock
armed stale
fires "$d"
printf '7' > "$d/timer-fire-timer-1"
: > "$d/reconcile"
run r2
check "19 ... after the term as well: a fire of another generation stops the run, the journal decides nothing by it" bash -c "grep -q 'a stale event — the fire is of the wait 7' '$d/r2.out' && grep -q 'stopped: the outcome of a request is unknown' '$d/r2.out'"
check "19 ... the journal after the stopped run" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
"

armed cancelled
"$P" cancel "$d" timer-1 > "$d/cancel.out" 2>&1
check "20 the owner cancels the open wait: a resolution by refusal" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
resolved timer-1 refused cancelled due=cancelled
"
run r2
check "20 ... the machine takes the refusal and ends in its error state" has "$d/r2.out" "finished Errored"
fires "$d"
run r3
check "20 the late answer of the cancelled wait is not the answer of anything" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
resolved timer-1 refused cancelled due=cancelled
"
check "20 ... and a second answer of the timer changes nothing either" bash -c "grep -q 'finished Errored' '$d/r3.out' && test \"\$(n_calls '$d')\" -eq 1"

# ---- 22–24. the right withdrawn; a request killed on the way -------------------------------------------------------
# 22. killed after the admission of ci-2 and before the call; the secret is withdrawn (its file is gone); the resume
#     sends nothing: not the call, not the lookup — the instance waits for a person.
http httpwithdrawn 'pending\npassed\n'
echo ci-2 > "$d/kill-before-provider"
run r1
rm "$root/token"
: > "$d/reconcile"
run r2
check "22 after the withdrawal nothing goes out: the lookup is not asked" bash -c "grep -q 'ci lookup ci-2: the right is withdrawn' '$d/r2.out' && grep -q 'stopped: the outcome of a request is unknown' '$d/r2.out'"
check "22 ... the server got one request in all" bash -c "test \"\$(builds)\" -eq 1"
check "22 ... and the journal is not touched" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
done timer-1 applied elapsed
intend ci-2
admit ci-2
"

# 23. the secret is withdrawn while the machine waits on the timer: the next call is a refusal that is recorded —
#     nothing is asked — and the machine ends in its error state.
printf 's3cr3t-token-of-the-proof\n' > "$root/token"
http httpwithdrawn2 'pending\npassed\n'
"$P" run "$d" "$kit/poll.alula.md" "$kit/registry.md" "$d/input.json" r1 > "$d/r1.out" 2>&1 &
wp=$!
i=0; while [ "$i" -lt 100 ] && ! grep -q 'timer call timer-1' "$d/r1.out" 2>/dev/null; do i=$((i + 1)); sleep 0.02; done
rm "$root/token"
wait $wp
check "23 the secret withdrawn during the wait: the next call is not asked" bash -c "grep -q 'ci ci-2: the right is withdrawn' '$d/r1.out' && test \"\$(builds)\" -eq 1"
check "23 ... the refusal is recorded, the machine ends in its error state" journal "$d" "intend ci-1
admit ci-1
done ci-1 applied pending
intend timer-1
admit timer-1
due timer-1 AT GEN
done timer-1 applied elapsed
intend ci-2
admit ci-2
done ci-2 refused right-withdrawn
"
check "23 ... finished" has "$d/r1.out" "finished Errored"

# 24. the executor is killed while the request is on the way (the server holds its reply). The request reached the
#     check: the resume does not ask it again, it asks the status of that call and settles by it.
printf 's3cr3t-token-of-the-proof\n' > "$root/token"
http httponway 'SLOW\npassed\n'
"$P" run "$d" "$kit/poll.alula.md" "$kit/registry.md" "$d/input.json" r1 > "$d/r1.out" 2>&1 &
kp=$!
i=0; while [ "$i" -lt 100 ] && ! grep -q 'ci http call 1 ci-1 /build/abc' "$d/r1.out" 2>/dev/null; do i=$((i + 1)); sleep 0.02; done
kill -9 $kp 2>/dev/null; wait $kp 2>/dev/null
check "24 the executor was killed with the request on the way: no reply, no record" journal "$d" "intend ci-1
admit ci-1
"
: > "$d/reconcile"
run r2
check "24 ... the resume asks the status of that call, not the check" bash -c "grep -q 'ci http lookup ci-1: /status/' '$d/r2.out' && grep -q 'resolved ci-1 by status=200' '$d/r2.out' && grep -q 'finished Done' '$d/r2.out'"
check "24 ... the check was asked once in all" bash -c "test \"\$(builds)\" -eq 1"
check "24 ... and nothing was sent with the withdrawn secret after the kill" lacks "$d/r2.out" "the right is withdrawn"

kill $ps 2>/dev/null; trap - EXIT

rm -rf "$root"
if [ "$fails" -eq 0 ]; then say "executor proof: all passed"; else say "executor proof: $fails failed"; exit 1; fi
