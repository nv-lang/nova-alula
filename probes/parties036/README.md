# The stand of step 1: two operations of one party through the existing variant types

[Design](../../docs/alula-036.md) · [Проект](../../docs/alula-036.ru.md) (3.1: the contracts of the standard parties)

From the repository root with the SDK of Oracle 0.1.19 on `PATH`:

    nova build src/alula.nv -o "$PWD/target/alula"
    bash probes/parties036/proof.sh target/alula        # 17 checks: the stand, the limits of the language, what is not applied

The stand is the first task of the contract (the plan of the parties, edition 2): a minimal machine, `process.alula.md`, and the registry of the host, `registry.md`, for ONE party «процесс» with TWO operations — «выполнить» and «спросить состояние». Nothing is run: the tests feed the answers. The compiler is not changed.

## The form

- The input of the service is a record with the one field `обращение` (`call`) of the type `ProcessCall`, a variant: `Выполнить { программа, аргумент, папка }` (`RunIt`) or `Спросить { идентификатор }` (`QueryIt`). The request of a state of appeal constructs the form with its own payload: `ProcessCall.Выполнить { программа: вход.программа, … }`.
- The result is the variant `ИтогПроцесса` (`ProcessResult`): `Завершено { код, вывод }`, `НеЗапущено { причина }`, `Состояние { идентификатор, работает }`. The rows of the appeal name the form and bind its fields; the branch by the payload is a fork after the appeal.
- The identifier of the process is its own field of the input, never the argument of the command.
- The JSON names are those of the lead's copy (`~/work/stage0.P3G6yAoR/single`): the types and the party of the tree are equal to it. The names are given by the table `## Имена` — in the machine and in the registry; the machine has a dictionary for some words and refuses a row that changes nothing (AL-60), the registry has none and needs every row.

## What was met on the way (each is a check of the proof)

| | What | The message |
|---|---|---|
| R | **The Russian problem.** A Cyrillic name of the TYPE of the variant itself: the field of the record that refers to it keeps its source name in the tree, and the tree refuses it. Cyrillic names of the forms, of the fields and of the record are fine (they are the stand). The way round in the stand: the type of the variant is `ProcessCall` in the source, with a row of the name | `the type Обращение is not declared at 0` |
| L2 | A variant as the input of a service | `service input must be a declared record` |
| L3 | An id of a party with a dot (two bindings of one implementation) | `the id of a party must be lower case latin` — such a stand compiled with `process_run` and `process_state` (the alternative of the plan; it is not kept) |
| L4 | A condition on a row of an answer | `a row of an appeal has no condition` |
| L5 | **A wrong payload of the request is not caught by the check**: a number where the form wants a string passes `alula check` and the tree carries the number | — |
| L6 | A form that the type of the result does not have | refused with the place |
| L7 | A field of the input that the machine does not have | refused with the place |

## What the engine does with an answer that is not the answer of the request (the tests `x-*`)

| The answer | What happens |
|---|---|
| a variant of ANOTHER operation (the form `State` to the request `RunIt`), or the form of another operation after the request of the state | the request is CLOSED, the machine gets neither an answer nor a failure: the appeal stays without an open request — a silent stall; the right answer after it is not taken either |
| a wrong payload (a string where the form wants a number) | the same |
| an answer to a request that is not open | not applied; the open request stays and takes its right answer after it |

The stall is the finding for the contract: the plan says "to check that the variant of the answer fits the request before it is given to the machine" — that is the executor's boundary, and what the executor does on a mismatch (a refusal to the machine, or keeping the request open) is a decision to take before the providers are moved.

Not shown here: the other five parties (they take the same form); any real run of a command; the alternative of several typed declarations as a kept stand.
