#!/bin/bash
# The proof of the stand of step 1 (the plan of the parties, v2): two operations of ONE party through the existing
# variant types, and what was met on the way — each by its own message or its own observation.
#   1. the stand: the check is ok, 8 tests pass, compile -> render -> compile gives the same tree (apart from the title),
#      the tree carries one party whose request is a variant and whose result is a variant;
#   2. the limits of the language (a copy of the stand is changed, and `alula check` MUST refuse it, or MUST let it
#      through where the limit is exactly that):
#      R  the Russian problem (the fixture russian-type-name/): with a Cyrillic name of the TYPE OF THE VARIANT the
#         field of the record that refers to it keeps its source name in the tree ("is not declared"). A type may not be
#         named in Latin in a Russian file (the guard of the source language), so a Russian file cannot use this form
#         today; the stand is English for that reason.
#      L2 a variant as the input of a service: "service input must be a declared record";
#      L3 an id of a party with a dot: "must be lower case latin" (two bindings of one implementation are named
#         without a dot — such a stand compiled too);
#      L4 a condition on a row of an answer: "a row of an appeal has no condition" — the branch is a fork after it;
#      L5 a wrong payload of the REQUEST is not caught by the check (shown, not refused);
#      L6 a form that the type of the result does not have; L7 a field of the input that is not there.
#   3. what the engine does with an answer that is not the answer of the request (the tests x-*): a variant of another
#      operation or a wrong payload closes the request and gives the machine nothing — the appeal stays without an open
#      request and without a failure; an answer to a request that is not open is not applied, the request stays open.
# Run: bash proof.sh <the built alula>        (the journal of the host is taken from examples/journal.md of the package)
set -u
A=${1:?pass the built alula}
A=$(cd "$(dirname "$A")" && pwd)/$(basename "$A")
here=$(cd "$(dirname "$0")" && pwd)
journal=$(cd "$here/../../examples" && pwd)/journal.md
work=$(mktemp -d /tmp/parties036-proof.XXXXXX)
fails=0
say() { printf '%s\n' "$*"; }
check() { local name=$1; shift; if "$@"; then say "PASS $name"; else say "FAIL $name"; fails=$((fails + 1)); fi; }
# refused <name> <machine> <registry> <the message it must be refused with>
refused() {
    local out rc
    out=$("$A" check "$2" --registry "$3" --journal "$journal" 2>&1); rc=$?
    if [ $rc -ne 0 ] && printf '%s' "$out" | grep -qF "$4"; then say "PASS $1"; else say "FAIL $1: $out"; fails=$((fails + 1)); fi
}
# mut <name> <sed script> : copies of the working machine and registry under $work/<name>
mut() {
    mkdir -p "$work/$1"
    sed "$2" "$here/process.alula.md" > "$work/$1/process.alula.md"
    sed "$2" "$here/registry.md" > "$work/$1/registry.md"
}

# ---- 1. the stand --------------------------------------------------------------------------------------------------
out=$("$A" check "$here/process.alula.md" --registry "$here/registry.md" --journal "$journal" 2>&1)
check "1 the check of the stand is ok" test "$out" = ok
out=$("$A" test "$here" -v --registry "$here/registry.md" --journal "$journal" 2>&1)
check "1 eight tests pass (4 of the way, 4 of what is not applied)" bash -c "printf '%s' \"\$0\" | grep -q '^8 of 8 tests passed'" "$out"
"$A" compile "$here/process.alula.md" --registry "$here/registry.md" --journal "$journal" -o "$work/a.alula.json" > /dev/null 2>&1
"$A" render "$work/a.alula.json" --registry "$here/registry.md" --journal "$journal" -o "$work/a.rendered.alula.md" > "$work/render.out" 2>&1
"$A" compile "$work/a.rendered.alula.md" --registry "$here/registry.md" --journal "$journal" -o "$work/b.alula.json" > /dev/null 2>&1
# the render names the machine by its id in `title`; all else is compared
check "1 compile -> render -> compile gives the same tree (apart from the title)" python3 - "$work/a.alula.json" "$work/b.alula.json" <<'PY'
import json, sys
a = json.load(open(sys.argv[1])); b = json.load(open(sys.argv[2]))
a.pop("title", None); b.pop("title", None)
sys.exit(0 if a == b else 1)
PY
check "1 ... the render said nothing that is lost" test ! -s "$work/render.out"
python3 - "$work/a.alula.json" > "$work/tree.txt" <<'PY'
import json, sys
t = json.load(open(sys.argv[1]))
for p in t["parties"]:
    print("party", p["id"], p["input_type"], p["result"], [(f["name"], f["type"]) for f in p["input"]])
for s in t["states"]:
    if s["kind"] == "appeal":
        for i in s["inputs"]:
            v = i["value"]
            print("request", s["name"], i["field"], v.get("type"), v.get("name"), sorted(v.get("fields", {})))
    for r in s.get("rows", []):
        e = r.get("event", {})
        print("row", s["name"], e.get("kind"), e.get("variant"), sorted(e.get("bind", {})))
PY
check "1 the tree: one party; the record of the input has the one field call of the type ProcessCall" grep -qF "party process ProcessRequest ProcessResult [('call', 'ProcessCall')]" "$work/tree.txt"
check "1 ... the first request is the form RunIt of ProcessCall with its own three fields" grep -qF "request Run call ProcessCall RunIt ['argument', 'folder', 'program']" "$work/tree.txt"
check "1 ... the second request is the form QueryIt with its own one field" grep -qF "request Ask call ProcessCall QueryIt ['identifier']" "$work/tree.txt"
check "1 ... the rows of the answers name the forms with their own fields" bash -c "grep -qF \"row Run answer_variant Completed ['code', 'output']\" '$work/tree.txt' && grep -qF \"row Run answer_variant NotStarted ['reason']\" '$work/tree.txt' && grep -qF \"row Ask answer_variant State ['identifier', 'running']\" '$work/tree.txt'"

# ---- 2. the limits -------------------------------------------------------------------------------------------------
# R: the Russian problem, on the fixture: everything is named in Russian, the type of the variant included
refused "R the Russian problem: a Cyrillic name of the type of the variant — the field of the record keeps the source name in the tree" \
    "$here/russian-type-name/process.alula.md" "$here/russian-type-name/registry.md" 'the type Обращение is not declared'
check "R ... the fixture is all Russian (a Latin name of a type is refused in a Russian file by the guard of the source language)" bash -c "! grep -qE '^(ProcessCall|\\| RunIt|  \\| RunIt|  \\| QueryIt)' '$here/russian-type-name/process.alula.md'"
mkdir -p "$work/l2"; cp "$here/process.alula.md" "$work/l2/"
sed 's/^| process | ProcessRequest |/| process | ProcessCall |/' "$here/registry.md" > "$work/l2/registry.md"
refused "L2 a variant as the input of a service" "$work/l2/process.alula.md" "$work/l2/registry.md" 'service input must be a declared record'
mut l3 's/| process | process | service |/| process | process.run | service |/; s/^| process | ProcessRequest |/| process.run | ProcessRequest |/'
refused "L3 an id of a party with a dot" "$work/l3/process.alula.md" "$work/l3/registry.md" 'the id of a party must be lower case latin'
mut l4 's/response: Completed { code: c, output: out } |  | code = c/response: Completed { code: c, output: out } | c == 0 | code = c/'
refused "L4 a condition on a row of an answer" "$work/l4/process.alula.md" "$work/l4/registry.md" 'a row of an appeal has no condition'
mut l5 's/program: input.program/program: 5/'
out5=$("$A" check "$work/l5/process.alula.md" --registry "$work/l5/registry.md" --journal "$journal" 2>&1)
check "L5 the check lets a wrong payload of the request through: a number where the form wants a string" test "$out5" = ok
"$A" compile "$work/l5/process.alula.md" --registry "$work/l5/registry.md" --journal "$journal" -o "$work/l5.alula.json" > /dev/null 2>&1
check "L5 ... and the tree carries the number in the field of the string type" python3 - "$work/l5.alula.json" <<'PY'
import json, sys
t = json.load(open(sys.argv[1]))
v = t["states"][0]["inputs"][0]["value"]["fields"]["program"]
sys.exit(0 if v == {"op": "lit", "value": 5} else 1)
PY
mut l6 's/response: Completed { code: c, output: out } |/response: Completed2 { code: c, output: out } |/g'
refused "L6 a form that the type of the result does not have" "$work/l6/process.alula.md" "$work/l6/registry.md" 'l6/process.alula.md'
mut l7 's/folder: input.folder/folder: input.no_such/'
refused "L7 a field of the input that the machine does not have" "$work/l7/process.alula.md" "$work/l7/registry.md" 'l7/process.alula.md'

# ---- 3. what is not applied ----------------------------------------------------------------------------------------
n8=$(printf '%s' "$out" | grep -c '^8 of 8 tests passed')
nx=$(printf '%s' "$out" | grep -c '^ok .*tests/x-')
check "3 a variant of another operation and a wrong payload close the request and give the machine nothing (the appeal stays, no failure); an answer to a request that is not open is not applied" test "$n8" -eq 1 -a "$nx" -eq 4

rm -rf "$work"
if [ "$fails" -eq 0 ]; then say "parties036 proof: all passed"; else say "parties036 proof: $fails failed"; exit 1; fi
