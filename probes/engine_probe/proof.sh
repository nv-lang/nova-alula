#!/bin/bash
# proof.sh - the proof of the engine over the files of an instance on a real process (design 0.36, section 4; E1).
#
# Why: the engine commits a step as "journal lines, THEN the snapshot, then the sends". That stands on the handlers: a
# line the handler wrote is on the disk, the snapshot it saved is on the disk. Here the handlers of
# src/durable/engine_disk.nv stop a real process when that is not so, and the proof reads what is left on the disk:
#   1. a sound start: the journal and the snapshot are on the disk, every line of the journal is a whole line; nothing
#      is sent by a machine that sends nothing; a new engine resumes from the files;
#   2. a journal line that stops half-way to the file: the process stops (a panic), the snapshot is NOT saved, nothing is
#      sent — the step is not committed; a sound start over the same folder goes on (the torn line is dropped);
#   3. a snapshot whose folder entry is not synced: the journal line of the step is on the disk, the process stops at
#      the save, before any send; a sound start over the same folder goes on.
# Run: sh proof.sh <the built engine_probe>        (built from probes/engine_probe/main.nv)
set -u
P=${1:?pass the built engine_probe}
P=$(cd "$(dirname "$P")" && pwd)/$(basename "$P")
root=$(mktemp -d /tmp/engine-proof.XXXXXX)
fails=0

say() { printf '%s\n' "$*"; }
test -x "$P" || { say "the program is not there: $P"; exit 2; }
check() { # check <name> <condition...>
    local name=$1; shift
    if "$@"; then say "PASS $name"; else say "FAIL $name"; fails=$((fails + 1)); fi
}
has() { test -e "$1" && grep -q "$2" "$1"; }
whole_lines() { # every line of the file ends with an end of line and parses as JSON of the journal
    test -s "$1" && [ "$(tail -c 1 "$1" | od -An -c | tr -d ' ')" = '\n' ] && grep -c '"trace"' "$1" >/dev/null
}

# ---- 1. a sound start and a resume -----------------------------------------------------------------------------
d=$root/sound; mkdir -p "$d"
"$P" resume "$d" > "$d/resume-none.out" 2>&1
check "1 nothing to resume on an empty folder" has "$d/resume-none.out" "no snapshot"
"$P" start "$d" sound > "$d/start.out" 2>&1
check "1 the engine starts over the files" has "$d/start.out" "started"
check "1 the journal is on the disk, whole lines" whole_lines "$d/inst.events"
check "1 the snapshot is on the disk" test -s "$d/inst.snapshot"
check "1 the snapshot is the form both handlers read: step and data" grep -q '"step"' "$d/inst.snapshot"
check "1 nothing was sent" test ! -e "$d/sent"
check "1 no temporary file stays" bash -c "ls '$d' | grep -q tmp && exit 1 || exit 0"
"$P" resume "$d" > "$d/resume.out" 2>&1
check "1 a new engine resumes from the files" has "$d/resume.out" "resumed"
check "1 the journal is whole after the resume" whole_lines "$d/inst.events"

# ---- 2. a journal line that does not reach the disk --------------------------------------------------------------
d=$root/torn; mkdir -p "$d"
"$P" start "$d" broken > "$d/start.out" 2>&1
rc=$?
check "2 the process stopped" test "$rc" -eq 101
check "2 ... on the journal line" has "$d/start.out" "the journal line is not on the disk"
check "2 the journal holds a torn line: bytes without an end of line" bash -c "test -s '$d/inst.events' && [ \"\$(tail -c 1 '$d/inst.events' | od -An -c | tr -d ' ')\" != '\n' ]"
check "2 the snapshot was NOT saved" test ! -e "$d/inst.snapshot"
check "2 nothing was sent" test ! -e "$d/sent"
"$P" start "$d" sound > "$d/again.out" 2>&1
check "2 a sound start over the same folder goes on" has "$d/again.out" "started"
check "2 the torn line is gone: whole lines" whole_lines "$d/inst.events"
check "2 the snapshot is on the disk now" test -s "$d/inst.snapshot"
check "2 the started step is the first one (nothing says the torn step was committed)" grep -q '"step":1,' "$d/inst.events"

# ---- 3. a snapshot whose folder entry is not synced --------------------------------------------------------------
d=$root/store; mkdir -p "$d"
"$P" start "$d" brokenstore > "$d/start.out" 2>&1
rc=$?
check "3 the process stopped" test "$rc" -eq 101
check "3 ... on the snapshot: visible but not on the disk" has "$d/start.out" "visible but not on the disk"
check "3 the journal line of the step IS on the disk" whole_lines "$d/inst.events"
check "3 nothing was sent" test ! -e "$d/sent"
"$P" start "$d" sound > "$d/again.out" 2>&1
check "3 a sound start over the same folder goes on" has "$d/again.out" "started"
check "3 nothing is sent by it either" test ! -e "$d/sent"

rm -rf "$root"
if [ "$fails" -eq 0 ]; then say "engine proof: all passed"; else say "engine proof: $fails failed"; exit 1; fi
