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
#      L2 a field table for a variant input: "requires a whole request";
#      L3 an id of a party with a dot: "must be lower case latin" (two bindings of one implementation are named
#         without a dot — such a stand compiled too);
#      L4 a condition on a row of an answer: "a row of an appeal has no condition" — the branch is a fork after it;
#      L5 the types of the fields of the REQUEST (fixed): a provable mismatch is refused at the place of the field, in the text and in a loaded tree,
#         on the English stand, the Russian one and a machine of 0.35; the payload has exactly the fields of the form; an id and a set of texts
#         are texts on the wire; what is not proven is not an error;
#      L6 a form that the type of the result does not have; L7 a field of the input that is not there.
#   3. the answer of the typed service with a wrong payload (0.36, fixed by the canon, the format section 1): the request closes once as a failure
#      FormNotFixed (the journal: `request_closed refused`), the failure row of the state runs, nothing is sent again; a redelivery and an answer after a
#      restart are discarded. The tests x-*: the wrong payload on both stands, the coercion to NoResult; the form of another operation is not changed yet.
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
refused "L2 a field table for a variant input" "$work/l2/process.alula.md" "$work/l2/registry.md" 'requires a whole request'
check "L2 whole variant requests, English and Russian" python3 "$here/whole.py" "$A"
mut l3 's/| process | process | service |/| process | process.run | service |/; s/^| process | ProcessRequest |/| process.run | ProcessRequest |/'
refused "L3 an id of a party with a dot" "$work/l3/process.alula.md" "$work/l3/registry.md" 'the id of a party must be lower case latin'
mut l4 's/response: Completed { code: c, output: out } |  | code = c/response: Completed { code: c, output: out } | c == 0 | code = c/'
refused "L4 a condition on a row of an answer" "$work/l4/process.alula.md" "$work/l4/registry.md" 'a row of an appeal has no condition'
# L5: the types of the fields of the request (fixed in 0.36, `check_request_types` of `src/machine_table/check.nv`): a statically provable mismatch is refused at the
# place of the field, the payload of the variant included; the text and a loaded tree are checked the same way; what is not proven is not an error of this check.
mut l5 's/program: input.program/program: 5/'
refused "L5 a number where the form of the request wants a string" "$work/l5/process.alula.md" "$work/l5/registry.md" '$.states[0].inputs[0].value.program: the expression 5 is of the type int, the field wants str'
"$A" compile "$work/l5/process.alula.md" --registry "$work/l5/registry.md" --journal "$journal" --lenient -o "$work/l5.alula.json" > /dev/null 2>&1
refused "L5 ... the same tree loaded as it is (a direct load of the tree)" "$work/l5.alula.json" "$work/l5/registry.md" '$.states[0].inputs[0].value.program: the expression 5 is of the type int, the field wants str'
mut l5b 's/argument: input.argument/argument: input.identifier/; s/RunIt { program: input.program, argument: input.identifier, folder: input.folder }/RunIt { program: input.program, argument: "a", folder: input.folder }/'
check "L5 a literal of the right type in the payload is a correct request" bash -c "test \"\$('$A' check '$work/l5b/process.alula.md' --registry '$work/l5b/registry.md' --journal '$journal' 2>&1)\" = ok"
mut l5c 's/program: input.program/program: output/'
check "L5 a str datum (output) in a str field is a correct request" bash -c "test \"\$('$A' check '$work/l5c/process.alula.md' --registry '$work/l5c/registry.md' --journal '$journal' 2>&1)\" = ok"
mut l5d 's/program: input.program/program: code/'
refused "L5 an int datum (code) in a str field" "$work/l5d/process.alula.md" "$work/l5d/registry.md" '$.states[0].inputs[0].value.program: the expression is of the type int, the field wants str'
mut l5e 's/ProcessCall.QueryIt { identifier: input.identifier }/ProcessCall.QueryIt { identifier: 7 }/'
refused "L5 the second request too: a number where the form QueryIt wants a string" "$work/l5e/process.alula.md" "$work/l5e/registry.md" '$.states[2].inputs[0].value.identifier: the expression 7 is of the type int, the field wants str'
# the Russian stand: the same in Russian
mkdir -p "$work/l5ru"; cp "$ru/registry.md" "$work/l5ru/"
sed 's/программа: вход.программа/программа: 5/' "$ru/process.alula.md" > "$work/l5ru/process.alula.md"
refused "L5 the Russian stand: a number where the form wants a string" "$work/l5ru/process.alula.md" "$work/l5ru/registry.md" '$.states[0].inputs[0].value.program: the expression 5 is of the type int, the field wants str'
# the machine of 0.35 with services (probes/standard-executor): a field of the record of the input itself, `int` and `int>=n` fit each other (AL-47)
poll=$here/../standard-executor; mkdir -p "$work/l5p"; cp "$poll/registry.md" "$work/l5p/"
sed 's/| ревизия | вход.ревизия |/| ревизия | вход.интервал |/' "$poll/poll.alula.md" > "$work/l5p/poll.alula.md"
refused "L5 a machine of 0.35 (probes/standard-executor): an int>=1 datum in a str field" "$work/l5p/poll.alula.md" "$work/l5p/registry.md" '$.states[0].inputs[0].value: the expression is of the type int>=1, the field wants str'
sed 's/| интервал | вход.интервал |/| интервал | 5 |/' "$poll/poll.alula.md" > "$work/l5p/poll.alula.md"
check "L5 a machine of 0.35: a literal 5 in a field int>=1 is a correct request (the bound is checked by the engine, AL-47)" bash -c "test \"\$('$A' check '$work/l5p/poll.alula.md' --registry '$work/l5p/registry.md' --journal '$journal' 2>&1)\" = ok"
sed 's/| интервал | вход.интервал |/| интервал | вход.ревизия |/' "$poll/poll.alula.md" > "$work/l5p/poll.alula.md"
refused "L5 a machine of 0.35: a str datum in a field int" "$work/l5p/poll.alula.md" "$work/l5p/registry.md" '$.states[2].inputs[0].value: the expression is of the type str, the field wants int'
# the payload has exactly the fields of the form (the rules of the engine: every declared field, no other), and one wrong field does not hide another
mut l5g 's/program: input.program/extra: "x", program: 5/'
refused "L5 a field the form does not have AND a field of another type: both are said" "$work/l5g/process.alula.md" "$work/l5g/registry.md" '$.states[0].inputs[0].value.extra: the field extra is not in ProcessCall.RunIt'
out5g=$("$A" check "$work/l5g/process.alula.md" --registry "$work/l5g/registry.md" --journal "$journal" 2>&1)
check "L5 ... the second one is said too (the unknown field does not hide it)" bash -c "printf '%s' \"\$0\" | grep -qF '\$.states[0].inputs[0].value.program: the expression 5 is of the type int, the field wants str'" "$out5g"
mut l5h 's/, folder: input.folder }/ }/'
refused "L5 a declared field that the payload does not give" "$work/l5h/process.alula.md" "$work/l5h/registry.md" '$.states[0].inputs[0].value.folder: the field folder of ProcessCall.RunIt is missing'
# the same two in a loaded tree
"$A" compile "$work/l5g/process.alula.md" --registry "$work/l5g/registry.md" --journal "$journal" --lenient -o "$work/l5g.alula.json" > /dev/null 2>&1
refused "L5 ... both in a loaded tree" "$work/l5g.alula.json" "$work/l5g/registry.md" 'the field extra is not in ProcessCall.RunIt'
"$A" compile "$work/l5h/process.alula.md" --registry "$work/l5h/registry.md" --journal "$journal" --lenient -o "$work/l5h.alula.json" > /dev/null 2>&1
refused "L5 ... the missing field in a loaded tree" "$work/l5h.alula.json" "$work/l5h/registry.md" 'the field folder of ProcessCall.RunIt is missing'
# an id is a text on the wire. The field of the input is an id, the field of the form is str (the registry says str): a correct request
uuid=5f2c9d1e-3b7a-4c8e-9f10-2a6b8d4e7c91
mkdir -p "$work/l5i"
sed "s/| program | str | the program to run |/| program | id | the program to run |/" "$here/process.alula.md" > "$work/l5i/process.alula.md"
cp "$here/registry.md" "$work/l5i/registry.md"
check "L5 an id datum (a field of the input of the type id) in a field str: a correct request" bash -c "test \"\$('$A' check '$work/l5i/process.alula.md' --registry '$work/l5i/registry.md' --journal '$journal' 2>&1)\" = ok"
# typed <the type of the field program in Types and in the registry> <the expression of the field program in the request> <the registry of the stand>
typed() {
    python3 - "$here/process.alula.md" "$here/registry.md" "$work/l5i/process.alula.md" "$work/l5i/registry.md" "$1" "$2" <<'PY'
import sys
machine, registry, out_m, out_r, field_type, expr = sys.argv[1:7]
m = open(machine).read(); r = open(registry).read()
old = "RunIt { program str,"
assert old in m and old in r
head = "RunIt { program " + field_type + ","
m = m.replace(old, head, 1).replace("program: input.program,", "program: " + expr + ",", 1)
r = r.replace(old, head, 1)
open(out_m, "w").write(m); open(out_r, "w").write(r)
PY
}
typed id "\"$uuid\"" "$here/registry.md"
check "L5 a live UUID as a text in a field id: a correct request" bash -c "test \"\$('$A' check '$work/l5i/process.alula.md' --registry '$work/l5i/registry.md' --journal '$journal' 2>&1)\" = ok"
typed id '"no"' "$here/registry.md"
refused "L5 a text that is not an id in a field id" "$work/l5i/process.alula.md" "$work/l5i/registry.md" '$.states[0].inputs[0].value.program: "no" is not an id'
typed id code "$here/registry.md"
refused "L5 an int datum in a field id" "$work/l5i/process.alula.md" "$work/l5i/registry.md" '$.states[0].inputs[0].value.program: the expression is of the type int, the field wants id'
typed '"sh" | "bash"' input.program "$here/registry.md"
check "L5 a str datum in a field of a set of texts: not proven, not an error of this check" bash -c "test \"\$('$A' check '$work/l5i/process.alula.md' --registry '$work/l5i/registry.md' --journal '$journal' 2>&1)\" = ok"
typed '"sh" | "bash"' '"no"' "$here/registry.md"
refused "L5 a text outside the set in a field of the set" "$work/l5i/process.alula.md" "$work/l5i/registry.md" 'is not in "sh" | "bash"'
# what is not proven: a variant of a type the machine does not declare is said by another check, an expression of an unknown type is not an error of this check
mut l5f 's/program: input.program/program: input.program + 1/'
out5f=$("$A" check "$work/l5f/process.alula.md" --registry "$work/l5f/registry.md" --journal "$journal" 2>&1)
check "L5 an expression whose type this check does not derive (input.program + 1) raises no issue of the types of the request" bash -c "! printf '%s' \"\$0\" | grep -qF 'the field wants'" "$out5f"
mut l6 's/response: Completed { code: c, output: out } |/response: Completed2 { code: c, output: out } |/g'
refused "L6 a form that the type of the result does not have" "$work/l6/process.alula.md" "$work/l6/registry.md" 'l6/process.alula.md'
mut l7 's/folder: input.folder/folder: input.no_such/'
refused "L7 a field of the input that the machine does not have" "$work/l7/process.alula.md" "$work/l7/registry.md" 'l7/process.alula.md'

# ---- 3. what the engine does with an answer of the typed service (the tests x-*) ------------------------------------------------------------------
# a wrong payload of the answer (0.36, the format section 1 "Сбой разбора"): the request closes ONCE as a failure FormNotFixed — the journal says `request_closed refused`
# (never `answered` before it), "On accept" does not run, nothing is written as an accepted answer, nothing is sent again; the step of the machine is the step of that
# failure (the row `failure` of the state); a redelivery and an answer after a restart are discarded before the step (`reply_discarded`). The order of the journal lines and
# the single closing are checked by the unit tests `src/machine_run/typed_answer_test.nv` on the engine itself — with a parse of the service too (the refusal of the
# parse and a text the codec does not read close as a refusal; a value of the parse not of its type is a defect of the host; "On accept": the row of the answer does not
# run, the row of the failure does). The stands have no parse: their path is the answer that does not read.
n8=$(printf '%s' "$out" | grep -c '^16 of 16 tests passed')
nx=$(printf '%s' "$out" | grep -c '^ok .*tests/x-')
check "3 the tests of the wrong payload pass on both stands: the refusal, one send, the restart, the redelivery; the tests x-mismatched-variant and x-operation-mismatch (a form of another operation) and x-wrong-request (a request that is not open) pass as before" test "$n8" -eq 1 -a "$nx" -eq 8
# the control: a correct answer is taken (the tests run-ok-alive, run-failed, run-not-started, state-gone are among the 16)
check "3 ... the control: the 8 tests of the way pass on the English stand" bash -c "printf '%s' \"\$0\" | grep -c '^ok .*parties036/tests/run-\|^ok .*parties036/tests/state-gone'" "$out" | grep -qx 4
# a code outside the list of the state comes to the machine as NoResult (4.3): the list of the state is [NoResult] only
mkdir -p "$work/coerce"
sed 's/^| failure(reason) |  | output = text(reason)<br>code = -3 | Failed |$/| failure(reason in [NoResult]) |  | output = text(reason)<br>code = -3 | Failed |/' "$here/process.alula.md" > "$work/coerce/process.alula.md"
cp "$here/registry.md" "$work/coerce/"
"$A" compile "$work/coerce/process.alula.md" --registry "$work/coerce/registry.md" --journal "$journal" -o "$work/coerce/process.alula.json" > /dev/null 2>&1
python3 - "$here/tests/x-wrong-payload.alula.test.json" "$work/coerce/coerce.alula.test.json" <<'PY'
import json, sys
t = json.load(open(sys.argv[1])); t["name"] = "coerce"
t["steps"] = t["steps"][:2]
t["steps"][1]["expect"]["data"] = {"output": "no_result"}
json.dump(t, open(sys.argv[2], "w"))
PY
outc=$("$A" test "$work/coerce" --registry "$work/coerce/registry.md" --journal "$journal" 2>&1)
check "3 a code outside the list of the state comes to the machine as NoResult (4.3): the datum holds the word of the reason the machine saw" bash -c "printf '%s' \"\$0\" | grep -q '^1 of 1 tests passed'" "$outc"
# the refusal is of the typed service of 0.36 only: a tree that carries 0.35 keeps `event_malformed` (the unit tests), the other parties are not touched

rm -rf "$work"
if [ "$fails" -eq 0 ]; then say "parties036 proof: all passed"; else say "parties036 proof: $fails failed"; exit 1; fi
