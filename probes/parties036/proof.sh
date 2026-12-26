#!/bin/bash
# The proof of the stand of step 1 (the plan of the parties, v2): two operations of ONE party through the existing
# variant types, and what was met on the way — each by its own message or its own observation.
#   1. the stand: the check is ok, the tests pass (8 on the English stand and the same 8 on the Russian one), compile -> render -> compile gives the same tree (apart from the title),
#      the tree carries one party whose request is a variant and whose result is a variant;
#   2. the limits of the language (a copy of the stand is changed, and `alula check` MUST refuse it, or MUST let it
#      through where the limit is exactly that):
#      R  the Russian stand (russian-type-name/): the same stand named in Russian throughout, the type of the variant included. It passes the check,
#         the same 8 tests, compile -> render -> compile, its external names are those of the English stand, an unknown type is still refused.
#         The cause (the host registry kept the written name of a type that a field named) is fixed in src/machine/host.nv.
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
# the folder holds the Russian stand too (its tests are the same 8): 16 = 8 + 8
check "1 sixteen tests pass: the 8 of the English stand and the same 8 on the Russian one (4 of the way, 4 of what is not applied, each)" bash -c "printf '%s' \"\$0\" | grep -q '^16 of 16 tests passed'" "$out"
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
# R: the Russian stand (russian-type-name/): everything is named in Russian, the type of the variant included. The cause was in the host registry: the
# field of a record that named a type kept the name as written (`Обращение`), though the rows of `## Имена` named the type (`ProcessCall`); the machine
# took the names of the contract of the service from the registry and could not find the type. For a Latin name the written name IS the JSON name,
# so an English registry never showed it. Fixed in `src/machine/host.nv` (`hs_rename_fields`); the test is in `src/machine/registry_v2_test.nv`.
ru=$here/russian-type-name
# the folder holds no compiled tree: the tests must read the source (a tree beside it would hide its errors)
check "R the Russian folder has no compiled tree (the tests read the source)" bash -c "! ls '$ru'/*.alula.json >/dev/null 2>&1"
check "R the Russian stand passes the check" bash -c "'$A' check '$ru/process.alula.md' --registry '$ru/registry.md' --journal '$journal' > '$work/ru-check.out' 2>&1"
ru_out=$("$A" test "$ru" --registry "$ru/registry.md" --journal "$journal" 2>&1)
check "R the Russian stand passes the same 8 tests" bash -c "printf '%s' \"\$0\" | grep -qF '8 of 8 tests passed'" "$ru_out"
check "R ... the fixture is all Russian (a Latin name of a type is refused in a Russian file by the guard of the source language)" bash -c "! grep -qE '^(ProcessCall|\| RunIt|  \| RunIt|  \| QueryIt)' '$ru/process.alula.md'"
"$A" compile "$ru/process.alula.md" --registry "$ru/registry.md" --journal "$journal" -o "$work/ru.alula.json" > /dev/null 2>&1
# the external names are those of the English stand: the types, the input, the data, the ends, the ids of the parties, the names and the kinds of the states,
# the fields of the requests and of the rows. What stays Russian is internal: the name of the party and the names of the bindings of the rows.
check "R the external names are those of the English stand" python3 - "$work/a.alula.json" "$work/ru.alula.json" <<'PY'
import json, sys
a, b = (json.load(open(f)) for f in sys.argv[1:3])
def outside(t):
    return {"types": t["types"], "input": t["input"], "data": t["data"], "ends": t["ends"], "initial": t["initial"],
            "parties": [p["id"] for p in t["parties"]], "states": [(s["name"], s["kind"]) for s in t["states"]],
            "requests": [[i["field"] for i in s.get("inputs", [])] for s in t["states"]],
            "rows": [[(r["event"].get("variant"), [x.get("target") for x in r.get("actions", [])], r.get("to")) for r in s.get("rows", [])] for s in t["states"]]}
x, y = outside(a), outside(b)
if x != y:
    for k in x:
        if x[k] != y[k]: print(k, "differs:", x[k], "!=", y[k])
    sys.exit(1)
PY
"$A" render "$work/ru.alula.json" --language ru -o "$work/ru.rendered.alula.md" > "$work/ru-render.out" 2>&1
"$A" compile "$work/ru.rendered.alula.md" --registry "$ru/registry.md" --journal "$journal" -o "$work/ru.again.alula.json" > /dev/null 2>&1
check "R the Russian stand: compile -> render (ru) -> compile gives the same tree" cmp -s "$work/ru.alula.json" "$work/ru.again.alula.json"
"$A" render "$work/ru.alula.json" --language en -o "$work/ru.en.alula.md" > /dev/null 2>&1
"$A" compile "$work/ru.en.alula.md" --registry "$here/registry.md" --journal "$journal" -o "$work/ru.en.alula.json" > /dev/null 2>&1
check "R ... render (en) -> compile with the English registry gives the same tree" cmp -s "$work/ru.alula.json" "$work/ru.en.alula.json"
mkdir -p "$work/ru-neg"; cp "$ru/registry.md" "$work/ru-neg/"
sed 's/{ обращение Обращение }/{ обращение ОбращениеНет }/' "$ru/process.alula.md" > "$work/ru-neg/process.alula.md"
refused "R an unknown type in the Russian machine is still refused" "$work/ru-neg/process.alula.md" "$work/ru-neg/registry.md" 'is not declared'
sed 's/{ обращение Обращение }/{ обращение ОбращениеНет }/' "$ru/registry.md" > "$work/ru-neg/bad-registry.md"
refused "R an unknown type in the Russian registry is still refused" "$ru/process.alula.md" "$work/ru-neg/bad-registry.md" 'is not declared'
# the record before the variant it names: the forward reference is resolved the same way
python3 - "$ru/process.alula.md" "$work/ru-neg/forward.alula.md" <<'PY'
import sys
s = open(sys.argv[1]).read(); rec = "ЗапросПроцесса { обращение Обращение }\n"
s = s.replace(rec, "", 1).replace("Обращение перечисление\n", rec + "Обращение перечисление\n", 1)
open(sys.argv[2], "w").write(s)
PY
"$A" compile "$work/ru-neg/forward.alula.md" --registry "$ru/registry.md" --journal "$journal" -o "$work/ru.forward.alula.json" > /dev/null 2>&1
check "R a record written before the variant it names gives the same tree" cmp -s "$work/ru.alula.json" "$work/ru.forward.alula.json"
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
n8=$(printf '%s' "$out" | grep -c '^16 of 16 tests passed')
nx=$(printf '%s' "$out" | grep -c '^ok .*tests/x-')
check "3 a variant of another operation and a wrong payload close the request and give the machine nothing (the appeal stays, no failure); an answer to a request that is not open is not applied — on both stands" test "$n8" -eq 1 -a "$nx" -eq 8

rm -rf "$work"
if [ "$fails" -eq 0 ]; then say "parties036 proof: all passed"; else say "parties036 proof: $fails failed"; exit 1; fi
