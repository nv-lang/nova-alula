# The stand of step 1: two operations of one party through the existing variant types

[Design](../../docs/alula-036.md) · [Проект](../../docs/alula-036.ru.md) (3.1: the contracts of the standard parties)

From the repository root with the SDK of Oracle 0.1.19 on `PATH`:

    nova build src/alula.nv -o "$PWD/target/alula"
    bash probes/parties036/proof.sh target/alula        # 18 checks: the stand, the limits of the language, what is not applied

The stand is the first task of the contract (the plan of the parties, edition 2): a minimal machine, `process.alula.md`, and the registry of the host, `registry.md`, for ONE party `process` with TWO operations — run to the end and ask the state. Nothing is run: the tests feed the answers. The compiler is not changed.

## The form

- The input of the service is a record with the one field `call` of the type `ProcessCall`, a variant: `RunIt { program, argument, folder }` or `QueryIt { identifier }`. The request of an appeal constructs the form with its own payload: `ProcessCall.RunIt { program: input.program, … }`.
- The result is the variant `ProcessResult`: `Completed { code, output }`, `NotStarted { reason }`, `State { identifier, running }`. The rows of the appeal name the form and bind its fields; the branch by the payload is a fork after the appeal.
- The identifier of the process is its own field of the input, never the argument of the command.
- The tree is one party with two operations: the types and the party are those of the lead's copy (`~/work/stage0.P3G6yAoR/single`).

## The Russian problem (`russian-type-name/`)

The same stand named in Russian throughout, the type of the variant included (`Обращение`), is refused: the field of the record that refers to the type keeps its source name in the tree — `the type Обращение is not declared at 0`. The Cyrillic names of the forms, of the fields and of the record are not the cause (each was tried apart). A Latin name of the type would be the way round, and it was tried: the stand compiled — but a type may not be named in Latin in a Russian file (the guard of the source language, `scripts/guards/check-source-language.py`), and it refuses that. So a Russian file cannot use the preferred form today; the stand is English for that reason, and the fixture keeps the Russian problem by its message. Not a change of the format is needed but a fix of the renaming of a nested type name (the lead's reading: the resolution of Russian names of a nested type).

## The limits met on the way (each is a check of the proof)

| | What | The message |
|---|---|---|
| R | the Russian problem above | `the type Обращение is not declared at 0` |
| L2 | a variant as the input of a service | `service input must be a declared record` |
| L3 | an id of a party with a dot (two bindings of one implementation) | `the id of a party must be lower case latin`; such a stand compiled with `process_run` and `process_state` (the alternative of the plan; not kept) |
| L4 | a condition on a row of an answer | `a row of an appeal has no condition` — the branch by the payload is a fork |
| L5 | **a wrong payload of the request is not caught by the check**: a number where the form wants a string passes `alula check`, and the tree carries the number | — |
| L6 | a form that the type of the result does not have | refused with the place |
| L7 | a field of the input that the machine does not have | refused with the place |

Also met: the names of a machine are given by the table `## Names` in the machine and in the registry, and the two tables are not the same — the machine has a dictionary for some words and refuses a row that changes nothing (AL-60), the registry has none and needs every row.

## What the engine does with an answer that is not the answer of the request (the tests `x-*`)

| The answer | What happens |
|---|---|
| a variant of ANOTHER operation (`State` to the request `RunIt`; `Completed` to the request `QueryIt`), or a wrong payload (a string where the form wants a number) | the request is CLOSED, the machine gets neither an answer nor a failure: the appeal stays without an open request — a silent stall; the right answer after it is not taken either |
| an answer to a request that is not open | not applied; the open request stays and takes its right answer after it |

The stall is the finding for the contract: the plan says "to check that the variant of the answer fits the request before it is given to the machine" — that is the executor's boundary, and what the executor does on a mismatch (a refusal to the machine, or keeping the request open) is a decision to take before the providers are moved.

Not shown here: the other five parties (they take the same form); any real run of a command; the alternative of several typed declarations as a kept stand.
