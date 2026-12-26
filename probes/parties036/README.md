# The stand of step 1: two operations of one party through the existing variant types

[Design](../../docs/alula-036.md) · [Проект](../../docs/alula-036.ru.md) (3.1: the contracts of the standard parties)

From the repository root with the SDK of Oracle 0.1.19 on `PATH`:

    nova build src/alula.nv -o "$PWD/target/alula"
    bash probes/parties036/proof.sh target/alula        # 47 checks: the stand, the limits of the language, what is not applied

The stand is the first task of the contract (the plan of the parties, edition 2): a minimal machine, `process.alula.md`, and the registry of the host, `registry.md`, for ONE party `process` with TWO operations — run to the end and ask the state. Nothing is run: the tests feed the answers. The compiler is not changed.

## The form

- The input of the service is a record with the one field `call` of the type `ProcessCall`, a variant: `RunIt { program, argument, folder }` or `QueryIt { identifier }`. The request of an appeal constructs the form with its own payload: `ProcessCall.RunIt { program: input.program, … }`.
- The result is the variant `ProcessResult`: `Completed { code, output }`, `NotStarted { reason }`, `State { identifier, running }`. The rows of the appeal name the form and bind its fields; the branch by the payload is a fork after the appeal.
- The identifier of the process is its own field of the input, never the argument of the command.
- The tree is one party with two operations: the types and the party are those of the lead's copy (`~/work/stage0.P3G6yAoR/single`).

## The Russian stand (`russian-type-name/`)

The same stand named in Russian throughout, the type of the variant included (`Обращение`), with a Russian registry. Its external names are those of the English stand (the rows
of `## Имена`), so the tests are the same 8 files (`tests/`); what stays Russian is internal: the name of the party and the names of the bindings of the rows.

It was refused at first (`the type Обращение is not declared at 0`). **The cause** was in the reader of the host registry (`src/machine/host.nv`, `hs_rename_fields`): the rows of
`## Имена` renamed the types, the forms and the fields, but the type that a field of a record (or of a form) named kept the name as written — `ЗапросПроцесса { обращение Обращение }`
gave the field the type `Обращение`, though the type is `ProcessCall` by its row. The machine takes the names of the contract of the service from the registry, so it registered
`Обращение` as a type of its own before reading `## Типы`, and the declaration of the machine came second. For a Latin name the written name IS the JSON name, so an English registry
never showed it (an English registry with a row that renames a type shows the same). The Cyrillic names of the forms, of the fields and of the record were not the cause.

**The fix**: one place, the field takes the JSON name of the type it names by the same rows (`hs_rename_spec`). No change of the format; no guard is bypassed. The test:
`src/machine/registry_v2_test.nv`, "registry v2 ru names: a field that names a type takes the JSON name of that type" — on the base it fails on the first field
(`spec` is `RecordType("ОтветСервиса")`), on the fix it passes.

What else was met while writing the Russian stand (not defects of the translator): a readable name of the contract (`код`, `аргумент`) has its JSON name fixed (`code`, `argument`)
and a row of `## Имена` for it is an error; a word of the glossary (`Вердикт`, `Готово`, `программа`) gets its name without a row, a row for it is an error (AL-60); `идентификатор`
gets `id` from the glossary, the row `| идентификатор | identifier |` is what keeps the name of the stand. The tests of the Russian stand must run on the folder without a compiled
tree: a tree beside the source hides the errors of the source.

## The types of the fields of the request (was the limit L5)

Before: a number where the form of the request wanted a string passed `alula check`, and the tree carried the number. Now (`check_request_types` of
`src/machine_table/check.nv`, called by the check of every machine): the expression of each field of the request of a party with a typed input (a service, a nested machine
with an input type) is compared with the type of the field of the input, the payload of a variant or of a record field by field. A **statically provable** mismatch is an
error at the place of the field: `$.states[0].inputs[0].value.program: the expression 5 is of the type int, the field wants str`. The text and a loaded tree are checked
the same way (one function, `check_machine`); the machines of 0.35 too.

What is a proof and what is not:

- a literal of another family (a number where a string is wanted, a text where a number is wanted); a datum, a constant, a parameter or a field of the input of another
  type; a variant or a record of another declared type; the same under `?`, `[]`, a dict, a tuple;
- **the payload of a variant or of a record has exactly the fields of its declaration**, with the rules of the engine for a value of the machine (`check_fields` of
  `src/machine/types.nv`): a field the form does not have (`the field extra is not in ProcessCall.RunIt`) and a declared field that the payload does not give
  (`the field folder of ProcessCall.RunIt is missing`; a field of an optional type too — the absence is written as `none`). Every wrong field is named; one does not
  hide the next. Nothing is proven when the machine does not declare the type or the form (another check says it);
- an **id and a value of a set of texts are texts on the wire**: an `id` fits a field `str` (the wire form is `Text`), a text of an unknown content fits neither an
  `id` nor a set — nothing is proven then; a literal is judged by its text (a live UUID is an id, `"no"` is not; `"sh"` is in `"sh" | "bash"`, `"no"` is not);
  two different sets are not a proof either; a datum of a set does not fit a field `int`;
- `int` and `int>=n` fit each other both ways (AL-47, as `specs_fit`): the bound is checked by the engine when the input is taken — a literal `0` in a field `int>=1`
  is not an error of this check;
- **not a proof**: a type the machine does not declare (another check names it), an expression whose type the check does not derive (a call of a tool, of a function of
  the catalog, arithmetic), a bare value given to an optional field (it fits), an optional given to a bare field (left as it was), a list or a dict literal (its type is
  not derived here).

What remains outside this check: an expression like `input.program + 1` (arithmetic on a string) is not typed by any check today; a payload built with `WithFields`
(a record with changed fields) is not unfolded here.

## The limits met on the way (each is a check of the proof)

| | What | The message |
|---|---|---|
| R | the Russian stand above (was: the Russian problem, `the type Обращение is not declared at 0` — fixed in the reader of the registry) | passes the check, the tests, compile -> render -> compile |
| L2 | a variant as the input of a service | `service input must be a declared record` |
| L3 | an id of a party with a dot (two bindings of one implementation) | `the id of a party must be lower case latin`; such a stand compiled with `process_run` and `process_state` (the alternative of the plan; not kept) |
| L4 | a condition on a row of an answer | `a row of an appeal has no condition` — the branch by the payload is a fork |
| L5 | the types of the fields of the request (was: **a wrong payload of the request was not caught by the check**) — fixed in 0.36, see below | `$.states[0].inputs[0].value.program: the expression 5 is of the type int, the field wants str` |
| L6 | a form that the type of the result does not have | refused with the place |
| L7 | a field of the input that the machine does not have | refused with the place |

Also met: the names of a machine are given by the table `## Names` in the machine and in the registry, and the two tables are not the same — the machine has a dictionary for some words and refuses a row that changes nothing (AL-60), the registry has none and needs every row.

## What the engine does with an answer that is not the answer of the request (the tests `x-*`)

| The answer | What happens |
|---|---|
| a **wrong payload** of the answer of the typed service (a string where the form wants a number) — fixed by the canon (the format, section 1 "Сбой разбора") | the request closes **once** as a failure `FormNotFixed`: the journal says `request_closed refused` and never `answered` before it; "On accept" does not run, nothing is written as an accepted answer, nothing is sent again; the step of the machine is the step of that failure — the row `failure` of the state takes it (here: `Failed`, the datum holds the word of the reason). A code outside the list of the state comes to the machine as `NoResult` (4.3). A redelivery, a correct answer after it, and an answer after a restart are discarded before the step (`reply_discarded`) |
| a variant of ANOTHER operation (`State` to the request `RunIt`; `Completed` to the request `QueryIt`) — not changed yet | the request is CLOSED, the machine gets neither an answer nor a failure: the appeal stays without an open request — a silent stall; the right answer after it is not taken either |
| an answer to a request that is not open | not applied; the open request stays and takes its right answer after it |

Both paths of "not of the form" are covered: an answer that does not read as the result, and **the refusal of the parse** of the service (the tool of the parse fails, or its text does not read into the result). A value of the parse that is not of its type is a defect of the host, not an answer not of the form: it is `machine_defect`, as before. "On accept": the answer is not taken, so its row does not run; the failure that closes the request is its own event, and its row of "On accept" runs, the same as for a refusal of a party.

How the fix is made: the engine closes an answered request **after** the step of the machine (before: before it); the machine refuses an unreadable answer of a typed service through the environment (`order_refusal`, a channel apart like the signals — the orders of the product machines and the journal codes are as they were), and the engine writes the line of the closing as a refusal. The other parties and the trees that carry a former version keep `event_malformed`. The tests of the engine itself: `src/machine_run/typed_answer_test.nv` (the order of the journal lines, one closing, the restart, the redelivery, a foreign id, the control, a tree of 0.35; with a parse: the refusal of the parse, a text the codec does not read, a defect of the host, a refusal of a party, the control).

## Checking the operation at the executor boundary

The direct event tests deliberately bypass the executor. The separate integration tests
in `src/machine_run/answer_contract_test.nv` use the same machine and registry with
[an explicit operation table](answer_contract.md). Run them from the package root with
`nova test src/answer_contract src/machine_run`.

Before delivering an answer, `guarded_arrival` looks up the open request by ID in
the engine snapshot. The party and the operation in the saved request select the
allowed result cases. For example, `Completed` can answer `RunIt` but causes a
single `FormNotFixed` refusal for `QueryIt`, including after a restart. The
executor issues no retry. The engine still handles unknown and closed IDs.
The typed decoder checks the payload itself.

This is an opt-in experiment for variant results on the wire. Unlisted operations
retain ordinary delivery. The host must supply the same binding on resume.
The CLI does not load this table. A standard binding will need coverage checks
against the service types and a pinned contract before dispatch.

Not shown here: the other five parties (they take the same form); any real run of a command; the alternative of several typed declarations as a kept stand.
