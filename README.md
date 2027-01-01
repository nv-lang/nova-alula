<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/alula-wordmark-mono-dark-en.svg">
    <img alt="alula" src="assets/logo/alula-wordmark-mono-light-en.svg" height="80">
  </picture>
</p>

# alula

**Alula 0.40.0 (in development) · machine format 0.38 · Nova Oracle 0.1.20 alpha**

This release covers the language, library, CLI and standard executor.
The [optional viewer](tools/viewer/README.md) has a separate build.
Its pinned NovaUI `graph.js` is unavailable from public sources.
You can build and use the core without NovaUI.

Start with the [runnable Retry example](examples/README.md#retry-and-progress).
It shows why a new request can appear even when the state name stays the same.
See the [Russian guide](docs/overview.md), [release notes](docs/release-039.ru.md)
and [language specification](spec/alula-spec.en.md).

**Alula governs application behavior and processes. The host connects the application to the outside world.**
The host can be written in Nova, JavaScript or another language. Each runtime supports a specific set of machine features.

Give a machine the facts it needs. Let its table decide what should happen next. For example, a waiting task and a free slot
are observations. `Reserve` is the machine’s proposal. The host checks current permissions and attempts the reservation
atomically. A successful reservation still leaves the task to be started. The host reports what happened, and the machine
chooses how to proceed. Keep that choice in one place so a policy change requires no matching edit to a host `if` or `switch`.

- For one decision over a coherent snapshot, use `Input` and a fork. Run the [six admission tests](examples/admission/README.md) with `alula test examples/admission`.
- For events that arrive independently, use signals. The [Echo machine](examples/echo.alula.md) handles each message as it arrives.
- For external calls, see the [service binding guide](docs/norms/local-service-binding.md) and the [machine, engine and host boundary](spec/alula-spec-7-12.en.md#7b-boundary-between-the-machine-engine-and-host).

[Task registry (RU)](docs/tasks.md)

## Designing an application

[0.38 upgrade and verification](docs/release-038.ru.md) · [Local machine API](probes/machine_api/README.md) · [Inspect a step](probes/inspect/README.md) · [Approval callbacks](probes/approval/README.md) · [Local timer discovery (RU)](docs/timer-watch.ru.md)

[0.37 service guide / Сервисы 0.37](probes/service037/README.md) · [0.36 integration plan](docs/alula-036.md) · [Единый проект 0.36](docs/alula-036.ru.md)

**Acceptance criterion.** Once the required operations are registered and available, adding a scenario should require no host code changes. Try a second application with the same host. Configure permissions and resources separately for each application.

1. Start with the goal, terminal outcomes and evidence for each outcome. Work backwards to the facts, events and actions needed. Agree on a list of processes and map every application function as in the table below.
2. Give facts and results explicit types. Use a fork for a single decision, a pure function for repeated computation, a state machine for a sequence of events and machine calls for independent processes. Check the runtime profile first.
3. Put sequencing, allowed parallelism, retry rules, failure handling and recovery decisions in Alula. The host checks arguments, permissions and object versions, enforces resource limits, performs operations and reports observations. It stores and restores state and receipts and delivers events.
4. Move a whole process and remove duplicate host transitions in the same change. If an operation is missing, describe its inputs, result, failures and use in a second scenario. Register only the capability needed, such as launching an approved command by ID with validated arguments.

The first row uses [Admission](examples/admission/README.md). The second sketches a possible continuation.

| Application function | Machine | Role | Host operations |
|---|---|---|---|
| Choose the next action | Admission | Choose idle, defer or reserve from backlog and capacity | None during the decision. The host supplies a snapshot |
| Start a task | Launch machine | Request launch after reservation and reconcile a lost response | Conditional reservation, launch, receipt lookup by key |

**Verification.** Test success, refusal and conflict. Change one table rule and verify the expected behavior change with the same host. Interrupt execution after an effect but before its response. On recovery, reconcile an unknown outcome before retrying. Duplicate confirmation must not repeat the effect. The same starting state and input sequence, including time observations, must yield the same decisions.

**Migration metrics.** Projects retiring runtime scripts should target zero Bash and Python lines across startup, background work, monitoring and cleanup. Before and after each stage, record physical lines of Alula, Nova, Bash and Python over a consistent file inventory, registered operation count and the fraction of agreed processes fully migrated. Count tests and build tools separately. A process still partly directed by the host counts as partial.

Report a limitation with a minimal machine, input, expected and actual outcomes, a reusable language or library proposal and an acceptance test. See also the [Russian guide](docs/overview.md#как-перенести-процесс-на-алулу).

## The package

The core of the language of state machines written as data, on [Nova](https://github.com/nv-lang/nova): a machine is a table of states and
rows (a file in Russian or in English, or its JSON tree, `"kind": "machine"`); one interpreter runs it, and a test (`"kind": "test"`) proves it. The package
was written inside the CrewHarness product (`unitcraft/crew-harness`, tasks 106-126) and extracted from it by task 144 of that repository; the
product now depends on this package.

## The name

The language is called **Alula** (the owner, 2026-10-21: "Alula - ОК"; the history of the choice is in [docs/history.md](docs/history.md)). Two meanings: the
star Alula in the paw of the Great Bear, from the Arabic "first leap" (a leap is the move of a machine from a state to a state), and the English *alula*, the small group of
feathers on the first digit of a bird's wing (from the Latin *ala*, "wing") that helps the bird to steer at a low speed. Until the format 2.14 the language was called Portolan. <!-- guard-allow(legacy-name): the history of the name -->

## Earlier versions

The following notes describe previous releases. For current files see [Current format](#current-format).

The program is `alula`, the files of machines are `*.alula.md` (`.txt`) and `*.alula.json`, the key of the version of a tree is `alula_version`, the line of the version of
a machine is `machine_version: alula-2.25`, the table of the words is a copy of [spec/alula-keywords.tsv](spec/alula-keywords.tsv). There is no transition period (the owner, 2026-10-20):
a file of the format 2.14 or older, a tree with the key of the former name and the former file names are refused with a message.

The format read here is **2.25** (the package 0.8.1 reads this one version; the line 2.18 - 2.24 is the history; the text of the specification is [spec/alula-spec.md](spec/alula-spec.md), the changelog with the marks AL-NN is [spec/alula-changelog.md](spec/alula-changelog.md): the text of 2.25 (AL-133, AL-134) over 2.24 (AL-123, AL-128 ... AL-132) over 2.23 with the clarifications AL-103 ... AL-112, which were written from this package; since version 0.3.2 the file lives here, it came from the methodology at the commit `0d95919`). Since task 148 the package has the name and the number of the format of the methodology; since task 149 it read the notation of 2.14 by the rules of 2.13 (AL-38 ... AL-49); since task 151 it reads and writes the formats 2.15 - 2.17 of the methodology (AL-51 ... AL-64): the JSON name of a name that leaves the machine is built by itself (the row of the section `## Имена`, the Latin name, the dictionary of the methodology pinned by the hash of its normative part (the version 11, `60383c370415`, up to 2.23; the version 13, `35c571ccda17`, since 2.24, the same in 2.25), the transliteration) and the brackets after a name are an error; ten spaces of the distinctness of the JSON names; a party of the kind `human` with `—` in the column `счётчик` is a party of a free input (no key `counter` in the tree); `—` in the table `Запрос` is "the same name"; the row `иначе` of a fork is needed only where the type does not prove the exhaustion. The table of the words is the table of the methodology of 2.17 as it is (219 rows), the samples of the methodology 2.17 (the agent step in both languages, the machine "Meeting") are the data of the tests and give the numbers and the JSON names of the methodology. Since task 152 (version 0.3.0) it reads and writes the syntax of the formats 2.18 - 2.22 (AL-65 ... AL-102): blocks `{ … }` in the actions and in the expressions, `=>` in the body of a function, a branch of `выбор` and a lambda, the word `функция` (`fn`), the types `строка`/`str`, `вещественное`/`f64`, `булево`, the ranges `a..b` and `a..=b`, the list functions as methods of a list, the insertions `"${x}"` (the new function of the catalog `concat`), `в […]`, the map `[k: v]` and `[]` by the expected type, the patterns of the events in braces, the bare names of the elements, `тип Имя перечисление …`, the comments `//`, the numbers `1_000` and `1e-7`, the closed list of escapes, and a new lossless lexer. The table of the words is that of 2.24. The tree `machine/2` and the hash of the dictionary are the same as in 2.17; the former forms are errors that name the new way. The 15 machines, the samples of the methodology and the 626 tests (621 and the 5 of the program) went through without a change of the trees or of the expectations. The details are in [src/machine_text/README.md](src/machine_text/README.md) and [src/machine/README.md](src/machine/README.md).
Since task 170 (version 0.5.0) it read and wrote the format 2.23 only (AL-115 ... AL-122): the code of a journal entry is a string `journal("code", key: value)`, the host functions have three classes (`pure`, `volatile`, `acting`), a volatile call may stand in the actions of a row, the order of a dict is the order of writing, `length` is for a list and a dict, the named arguments are for the journal forms only, the column `writes` says `actions` (`действия`), and the list functions are called list functions. The trees of 2.22 and the tables with `format: 2.22` are refused; there is no transition period (the history is in [docs/history.md](docs/history.md), item 39). The hashes of the samples of the files of functions were `ebb7658048b2` (ru) and `a9af85407c2b` (en) in 2.23.
Since task 181 (version 0.6.0) it read and wrote the format 2.24 only (AL-123, AL-128 ... AL-132, the history is in [docs/history.md](docs/history.md), item 40): tools are declared in the section `## Инструменты` and called as `name(arg)`, the standard ones are checked against the registry of the host at the load, a parse is one function per role (`parse_witness_reply`, `parse_author_reply`, `parse_lens_reply`) named in `разбор:` without brackets, a literal of the role is an error, the table by role of the registry is gone, `non_empty` is `require_non_empty`, the priorities of the operators are those of Nova. The trees of 2.23 and the tables with `format: 2.23` are refused; there is no transition period. The hashes of the samples of the files of functions were `818a4aaeef4f` (ru) and `431e7018e2bb` (en) in 2.24; the hash of the dictionary is `35c571ccda17` (the dictionary of the methodology of the version 13, 1270 pairs).
Since task 225 (version 0.7.0) it reads and writes the format 2.25 only (AL-133, AL-134, the history is in [docs/history.md](docs/history.md), item 41): the time of a machine is the stamp of the event, `событие.момент` (`event.at`), an integer of milliseconds since 1970-01-01 UTC that the engine puts once at the arrival of the event (the start event too; a repeated step and a kept answer that is taken again read the stamp of the step), the former standard function of the time is gone and its writing is an error with the hint (`new_id` is the only standard tool), a field `момент` / `at` of a signal or of a form is an error, and the catalog has two pure functions, `время_в_текст(мс)` (`time_to_text`) and `текст_во_время(т)` (`text_to_time`, the result is `?число`) for ISO 8601 in UTC with the suffix `Z`. The trees of 2.24 and the tables with `format: 2.24` are refused; there is no transition period. The hashes of the samples are in the log of the task.
Since task 230 (version 0.8.0) the checks of the package are called tests (AL-135, item 42 of [docs/history.md](docs/history.md)): the file `*.alula.test.json`, the format `test/0` (the former names are refused, see AL-135); since version 0.8.1 a file with the name of a test of before 0.8.0 (the AL-135 form) is named in a refusal, not skipped in silence: `alula test` prints `old file name, rename to *.alula.test.json: <path>` for each and exits with the code 2, `alula run` refuses such a name (AL-136, item 43 of [docs/history.md](docs/history.md)); the format of the language stays 2.25.
Since task 239 (version 0.9.0, epic 194, stream 4) the language is **2.26** (AL-137 ... AL-143): `alula version` prints `alula 0.9.0 (Alula 2.26, machine/2)`, the translator writes
`alula_version` 2.26. A file of 2.25 is moved to 2.26 by the script [tools/migrate-alula-226.py](tools/migrate-alula-226.py) (`python tools/migrate-alula-226.py [--dry-run]
[--alula <alula>] <file or folder>...`): the tables, the trees (rebuilt by `alula compile` with `--alula`), the libraries (the files of the package [libs/](libs/): `pause.alula.md`
and `cycle_arithmetic.alula.md` with their English twins, put beside the machine in `libs/` with their hashes) and the order of `все_данные` in the expected journals of the tests;
the code 0 means moved, 1 means moved with the places it does not decide (each as `file:line: kind: what to do`), 2 an error of the start. The examples and the samples of
the package are of 2.26 (moved by the script); the methodology set (508 tests) passes on a copy moved by it (criterion `scripts/accept-239.sh`).
Since task 241 (version 0.9.1, the language stays 2.26) a library does not write into the data of the machine: «Пауза» ([libs/pause.alula.md](libs/pause.alula.md), hash e7d85aa43589; the English twin d254e6297f61) has its own enumeration `ПричинаПаузы` and its own datum `причина`, the machine reads `Пауза.причина`, the parameter `код_остановки` and the requirement of `остановка` are gone; the functions, the types and the constants of a library use no parameter and no datum of it, two copies of one library share the functions and keep their data apart by the prefix of the instance; the built-in Pause of 2.25 is gone (a library is connected by its file only, the tree key `fragments` is refused); `alula convert --language en` and `alula render --language en` name the English twin of each library (`libs/pause.en.alula.md`) with its hash and write the twins beside `-o`; the migration script moves a connection of «Пауза» with the code of the halt (2.25 and 0.9.0) to 0.9.1 keeping the behavior; the criterion is `scripts/accept-241.sh`.
Since task 244 the program is **0.27.0**, the language **0.27** (AL-144 ... AL-147): `alula version` prints `alula 0.27.0 (Алула 0.27)`.
Версия программы = версия формата + номер исправления; до 0.27 — отдельный счёт 0.3…0.9 (программа) и 2.x (язык).
The header of a machine is `machine`, `revision` (the revision of the machine itself, an integer, 1 by default), `alula_version: 0.27`, `language`; of a library `library`, `alula_version`, `language`. In a file, “version” without qualification means `alula_version`; `revision` is the machine revision. The old keys `machine_version` and `format` are refused with the hint. The root of a tree says `"kind": "machine"` and `revision`, the root of a test `"kind": "test"` (no number of a schema after a slash). A library names its requirements in three sections (`## Требует данные`, `## Требует стороны`, `## Требует концы`). A party `machine <имя>` names no types: the translator takes the input and the result from the called machine beside the file (the program gives it the machines of the folder), the caller declares no copy of them. Files of 2.26 are moved by [tools/migrate-alula-227.py](tools/migrate-alula-227.py) (`python tools/migrate-alula-227.py [--dry-run] [--alula target/alula.exe] <file or folder>…`); the libraries in [libs/](libs/) are the files of the methodology 0.27. The criterion is `scripts/accept-244.sh`.
Since task 245 (stream P2 of 0.27) the examples and the samples of 2.26 moved by the script equal the files of the package, the copies of the sets pass after the script (the methodology 514 of 514, the product 81 of 81), and the places the script leaves to the owners are named in [docs/owner-places-0.27.md](docs/owner-places-0.27.md); `tools/check-alula-keywords.py --selftest` spoils the samples and the libraries with the forms before 0.27. The criterion is `scripts/accept-245.sh`.
Since task 253 the program is **0.28.0**, the language **0.28** (AL-148 ... AL-152): `alula version` prints `alula 0.28.0 (Алула 0.28)`. 0.28 is a breaking version without a transition period: the table of the parties has eight columns with `настройка` and `разбор` (`setting`, `parse`) after `вид`, the kind `gatekeeper` takes its setting by name without a type, `human(итог …)` with `—` in `счётчик` is the kind `свободный_ввод` (`free_input`), the keys `Набор` and `Проверка` stand one per item of a list (`;` between keys is an error), the rerun mode is the column `заново` of the table of the rows, the destination `то же` is one word `то_же`, `полный словарь` is `полный_словарь` (`full_map`), `<br>` is the only separator of the actions in a cell, `- Имя:` of a connection is `- Экземпляр:` (`- As:`), `Начальное состояние` is an item of a list; the tree writes `"kind": "free_input"`, `"restart": true` and `"parse": {"primitive": "<name>"}` without `type`. **The move to 0.28**: files of 0.27 are moved by [tools/migrate-alula-228.py](tools/migrate-alula-228.py) (`python tools/migrate-alula-228.py [--dry-run] [--alula target/alula.exe] <file or folder>…`); one run moves a folder «machine + libraries» whole (the hashes of the connections are counted over the new texts of the libraries of the same run), with `--alula` the trees are rebuilt by `alula compile`, a repeated run changes nothing, `--selftest` is the regression test of that; the code 0 means moved, 1 names the places the script does not decide, 2 is an error of the start. A file or a tree of 0.27 or older is refused with the hint that names the script; the seam of 2.25 is still read. The examples, the samples of the specification and the libraries in [libs/](libs/) are of 0.28 (moved by the script; the chat of task 251 is in the release, the 107 tests of the examples pass).

## Current format

For direct free input and transition outcomes see the [engine guide](src/engine/README.md#signal-receipts).

Alula 0.40.0 writes format 0.38 and reads compiled JSON trees from 0.37, 0.36, 0.35, 0.34, 0.33 and 0.32. The Markdown reader accepts those older headers but uses the current expression grammar. Both Russian and English sources require `!`, `&&` and `||`. In a Markdown table write `\|\|` for disjunction. Machine `revision` is independent of the language version.

Since 0.36 the rows of a machine read `input.<field>` directly: the conditions and actions of rows, "On entry", "On accept", the common events and the ends. A file of 0.35 keeps reading it only in the invariants of the input, the initial values and the upper bounds of the data, the Request, the Set, the profile and the idle term of a party; the check follows the version in the header of the file. In every version the input is not read before it is accepted (constants, the defaults of parameters, the limit of requests, the body of a function), and a library does not read the input of the machine that includes it. A file of 0.36, 0.37 or 0.38 reads a declared field only: the whole record of the input is not a value there, while a file of 0.35 may still read it where the input is read, as the CLI of 0.35.3 accepted. The report `input_reads` of a checked translation names the fields of the input by area and is not written into the tree.

For 0.36 sources, run `python3 tools/migrate-alula-237.py --dry-run machines libs` and repeat without `--dry-run` to apply the changes. Include dependent machines, their compiled trees, registries and libraries in the same invocation. The migration raises the version and recomputes library include hashes. Machine revisions, request values, and transitions retain their meaning. Host bindings and persisted instances follow the host's migration procedure.

A service appeal can use one expression, for example `- Request: GitLabRequest.PipelineStatus { project: 42, pipeline: 123 }`. The service registry declares the request and result types. Record inputs also support the field table. See the [GitLab contract example](examples/gitlab/README.md) and the [0.37 service adapter design](docs/tasks/185-service-adapters.ru.md).

Run `python3 tools/migrate-alula-236.py --alula ./alula-0.36 --dry-run machines libs` on a clean copy of 0.35 including its libraries and paired trees, then repeat without `--dry-run`. The tool raises the version, recomputes the hashes of the includes, writes the rows `xs += [x]` as the action of one element (`xs.добавить(x)` in a Russian file, `xs.push(x)` in an English one) and the paired trees with the action; a datum copied from the input stays. A file that reads the whole record of the input does not pass the check of 0.36: the tool needs a checked CLI of 0.36 (`--alula`), proves every machine in its new form before writing anything and names such a file. A compilation of such a file of 0.35 gives a tree of 0.35. `python3 tools/test_migrate_236.py --alula ./alula-0.36` is its regression test. Pass the libraries the machines include: a library that no migrated machine includes by its `- File:` line (`- Файл:`) is refused before any write, so for the kit of the examples `examples/` alone is enough and the root `libs/` is not needed. In a source the row form `xs += [x]` is rewritten in the column of actions of a table only (the header names it `Действия`/`Actions`), read as one whole action inside the cell and inside the body of a loop or of a choice (`для`/`for`, `если`/`if`, `иначе`/`else`): the target with its fields and keys, then a bracket group that is one element (`[a[0]]`, `[f(1, 2)]`, `[[1]]`). `x += [a] + [b]`, `[a, b]`, the same text in a condition, a datum, a comment or a fence is left as it is. The Russian sources of the official kit (`callee`, `fan`, `caller`, the library Pause, `chat`, `service-ru/ask`) come out named in Russian: the step is gated by the content of the file (the digest of the 0.35 source), never by `- machine:` or `- library:`, so a user's file is never renamed, whatever it is called; a paired tree may then differ only in the internal names of that file (the parameters, the parties, a datum without a JSON name) and in the references to them.

In 0.35 the section determines the declaration kind. In `## Types` start a record with its name, e.g. `Order { number int }`, and keep the kind after the name of an enumeration, e.g. `Status enum New | Accepted`. In `## Functions` write `bit(n int) -> bool => n == 0 || n == 1`. A tool in `## Tools` has no body. The prefixes `type` and `fn` are rejected. This also applies to libraries and type sets in v2 registries.

In 0.35 write `if xs.any{|x| x > 1} { 1 } else { 0 }`. Remove `then` and `то` from conditions. Use braced blocks for single-lambda list methods, including chains. Keep `xs.fold(0, |a, x| a + x)` and `xs.dict(|x| text(x), |x| x)`. Escape bars in Markdown cells.

Run `python3 tools/migrate-alula-235.py --alula /path/to/alula --dry-run machines libs` on a clean copy of 0.34 or preview 0.35, then repeat without `--dry-run`. Include registries, journals and libraries in the input directories. Paired trees are checked by recompilation. For source-only machines run the project tests after migration.

For Markdown with `не`, `и`, `или`, `not`, `and` or `or` as operators, migrate the complete source set including its libraries. Start with a copy. For 0.32 sources, first run the 0.32 to 0.33 migration. For 0.33 run `python3 tools/migrate-alula-234.py --alula /path/to/alula folder`. The script updates library hashes and keeps the machine revision. Review the diff, run the scenarios and repeat the migration to check for zero further changes.

The seam of 2.25 (decided by the fact, item 44 of [docs/history.md](docs/history.md)): the translator and the decoder still read a file and a tree of 2.25, because about
130 texts in 57 files of the tests of the package keep that form, and the tests of the readings and of the generator of 2.25 that take an example apart read the examples as they were, the snapshot [src/examples/v225/](src/examples/v225/); the scripts `tools/check-alula-*.py` read 2.26 only. The product set needs its owner: its machines send the signal of the machine `отмена` in an appeal of the agent, which 2.26 can not declare (only the signals of the protocol of a call); the script names the place.
Open questions to the methodology (a field with two JSON names named without its owner, the JSON name of a nested machine, the `title` of a tree) are in the logs of the tasks 149, 151, 152 and 154 of the CrewHarness repository. Task 154 aligned the package with the clarified text of the specification (AL-104 ... AL-111): the label of a form with fields is "формы", the bare names of the elements, the places of the empty `[]`, `новый_ид`, `то же, запуск заново`.

The [package manifest](nova.toml) declares HTTP and TLS. The [lock file](nova.lock.toml)
pins HTTP 0.5.2, TLS 0.5.0 and the transitive dependency Compress 0.4.2.
Alula 0.40.0 targets Nova Oracle 0.1.20 with Clang.
The v0.38.0 tag uses Oracle 0.1.19. Both releases write machine format 0.38.
The Windows CLI of 0.35.1 was also tested with Oracle 0.1.19 RC11 and Clang; 0.35.2, 0.35.3 and 0.36.0 were checked on Linux with the official Oracle 0.1.19.

## What is here

One folder under `src/` is one module `alula.<folder>` and one unit of tests (Oracle does not take a module in a folder below that).

| Module | What it is |
|---|---|
| `alula.engine` | the state machine engine: `Machine[S]`, `Engine`, the effects `Journal`, `Store`, `Link`, the journal line and the snapshot, in-memory handlers ([README](src/engine/README.md)) |
| `alula.machine_typed` | the general typed value contract of the integration (spec 017): the descriptors, the typed JSON, the canonical bytes and the digest of a value; the fixed vectors of the contract ([README](src/machine_typed/README.md)) |
| `alula.machine_manifest` | the public manifest of the machine and the identities of the integration: the projection of a checked tree, the fixed codec and envelope projections, the canonical bytes, the `contract_id` and the `artifact_id`, the strict reader of a foreign manifest ([README](src/machine_manifest/README.md)) |
| `alula.process_snapshot` | the sealed input manifest of a Process and its verification before the run: the HEAD object id, the staged entries of the index, the program digest and mode, the inventory of the worktree with removals; every difference is a drift, every unreadable input is a refusal by name ([README](src/process_snapshot/README.md)) |
| `alula.machine_profiles` | the interaction profiles of the parties at the machine border: the matrix kind → profile → bindings as code, the profile contract over the party declaration, the party bindings against the host ([README](src/machine_profiles/README.md)) |
| `alula.thin_host` | the universal tools of the thin host in the package (13: FS 6, processes 4, locks, parse_agent, sha256; the registry of the package — the canon, the guard of the methodology compares the rows) + the scripted test host and the reference host over the real FS; since П-2а the tree may be a forest of independent mounting points (one point — the previous grammar; several — the point name is the first path segment); acting — only through the outbox |
| `alula.battle_host` | the battle host of the thin tools (П-2): the real FS tree (since П-2а — several independent mounting points; the child's dir and log may be in different points), the real `run_command` over `Os` (exit code; the stdout capture is the D453 deferral), locks, sha256, and the REAL process primitives over the `Proc` effect (`start_process` spawns a process group, `process_running` is a `try_wait` on the held child, `stop_process` kills and waits); acting — through the outbox |
| `alula.machine` | the core of the machines: the dynamic `Value`, the types, the tree of an expression, the pure evaluator, the registry of the primitives of the host and the table of the journal codes (the language names two primitives and 35 codes, a host gives the rest as data: `registry.md`, `journal.md`), and the schemas `schema/` compiled in ([README](src/machine/README.md)) |
| `alula.examples` | tests only: the examples (`examples/`: 15 machines as JSON, 10 as tables, 68 tests, `registry.md`, `journal.md`) and the registry of the samples of the specification, embedded into the tests |
| `alula.machine_table` | the model of a machine, the decoder of the tree `machine/2`, the type syntax, the checks of a table (0.35) |
| `alula.machine_text` | the translator of tables (Russian and English, Alula 0.35; 2.25 for the texts of the tests) to the JSON and the reverse generator ([README](src/machine_text/README.md)) |
| `alula.machine_run` | the interpreter `AlulaMachine`, the state, the host of the primitives, nested machines (`machine` parties), the runner of tests |
| `alula.host`, `alula.host_impls` | the contract of the host of the tools (spec 7a, AL-130): `bind_pure`, `bind_volatile`, `bind_acting`, the records `ReadEnv` and `ActEnv`, the test host with counters by class and the check of the version of the world; the implementations in a separate module under the guard of the imports ([README](src/host/README.md)) |
| `alula.alula_cli`, program `alula` | the commands `compile`, `render`, `convert`, `check`, `summary`, `run`, `test`, `version` ([README](src/alula_cli/README.md)); `src/alula.nv` is the program |
| `alula.alula_tests`, `alula.alula_eq` | tests only: a folder of tests through the program; the circles of the program equal the library |
| `alula.machine_*` (the rest) | tests only: the proofs of the translator, the checks and the interpreter on the examples and on the samples of the specification |

## The map of the folders

| Folder | What it is |
|---|---|
| `spec/` | the source of the language: [alula-spec.md](spec/alula-spec.md) (Russian, normative), [alula-spec.en.md](spec/alula-spec.en.md) (the English translation), [alula-changelog.md](spec/alula-changelog.md) and [alula-changelog.en.md](spec/alula-changelog.en.md) (the changelog: what changed in each version, the marks AL-NN, the open questions), [alula-keywords.tsv](spec/alula-keywords.tsv) (the table of the words of both file languages); `spec/samples/` - the samples of the notation: the agent step in Russian and in English, the machine "Meeting" with its notes |
| `examples/` | [Language examples](examples/README.md) with 68 core tests, 39 chat tests and 6 tests of [application decisions](examples/admission/README.md) |
| `tools/` | the checks of the language, plain Python: `check-alula-keywords.py` (the table of words and the samples against it; the dictionary of the methodology is read from `--glossary <path>` or `ALULA_GLOSSARY`, without it that part is skipped with a message), `check-alula-samples.py` (the two samples of the agent step against each other), `check-alula-translation.py` (the English text of the specification against the Russian) |
| `docs/` | for readers: [overview.md](docs/overview.md), [data-types.md](docs/data-types.md), [debugging.md](docs/debugging.md), [history.md](docs/history.md) (the history of the language and its name), `diagrams/` (five SVG) |
| `assets/` | `logo/`: the mark, the wordmarks, the social picture ([README](assets/logo/README.md)) |
| `src/` | the package: one folder is one module `alula.<folder>` and one unit of tests |
| `scripts/` | the build of the program, the guards (`scripts/guards/`), the generators of the files of the package |
| `spikes/` | the notes and the reproductions of the defects of Oracle ([env](spikes/env/README.md)) |

The language specification is split after section 6. Run
`python tools/check-alula-translation.py --export-all` to build both single-file editions
in `spec/alula-full.ru.md` and `spec/alula-full.en.md`. Use `--export-ru` or
`--export-en` to write one edition to standard output.

The specification, the samples and the table of words were kept by the methodology (`unitcraft/ai-dev-methodology`) until version 0.3.1; since version 0.3.2 the
language is kept here, and the methodology keeps what is not the language: the journal, the glossary of the names, the specification of machines, the protocol of calls.
The copies that the tests embed (`src/machine_text/alula-keywords.tsv`, `src/machine_agent/cases/`) are checked against `spec/` by `scripts/guards/check-spec-copies.py`.

## The samples

The package holds the language and its own examples. The examples are in [examples/](examples/): the tables `*.alula.md`, the compiled `*.alula.json`, the tests `examples/tests/*.alula.test.json`, and the host of the examples, `registry.md` and `journal.md` (the primitive `close_agent_turn` and 51 journal codes). The smallest ones to start from: the caller and the callee (`caller`, `callee`), `echo` (a free input), `retry` (`same` and `same, rerun`), `verdict` (an enumeration with fields), `router` (the exhaustion of a fork), `pausable` (the library Pause), `keeper` (a gate), `batch` (a set of nested calls). The demo machine `chat` (one conversation with an agent: waiting, answer, refusal, cancel, timeout) has its own folder, [examples/chat/](examples/chat/README.md). [Admission](examples/admission/README.md) compares one snapshot with a stream of flags. `alula test examples` runs 117 tests (68 core, 39 chat, 6 admission, 4 [release pin checks](examples/README.md#checking-a-release-pin)).

The samples of the methodology (the agent step and the meeting) stay in `spec/samples/` as texts: the tests translate them, check the hashes and the numbers; the registry of their pilots is `spec/samples/registry.md`.

## What the package does not hold

A host registers its own primitives and journal codes as data (the files `registry.md` and `journal.md` beside its machines, `alula check --registry --journal`); the package knows only the language (spec 7a, AL-113). The machines of the product CrewHarness (`chat`, `dialog`, the hub) and the algorithms of the methodology (`agent_step`, `cycle_check`, `session_start`, `task_runner`, 54 primitives, 73 journal codes) were samples of this package until 0.3.2; since 0.4.0 they are data of their owners and live in the CrewHarness repository (`machines/product/`, `machines/methodology/`; the second moves to the methodology repository by a later task), where `alula test` runs their tests on the pinned version of this package. The dependency goes one way: the product depends on this package (the guard `scripts/guards/check-no-product-imports.py`).

## Limitations

The live store backend of the `сервис` party (`tools/service_call_backend.py`) supports Windows user DPAPI and [Linux protected storage](docs/linux-service-store.md). The host selects the provider in the initial `open` frame. Linux requires a private key file and Python with `cryptography`.

## Build and check

Load the Nova Oracle [0.1.20](https://github.com/nv-lang/nova/releases/tag/oracle-v0.1.20)
alpha SDK for your platform. Verify the archive against the release's `SHA256SUMS`
before extracting it. Use the compiler, std and runtime from that same archive.
See [oracle.pin](oracle.pin) and [release readiness](docs/tasks/199-release-readiness.ru.md).
On Selectel, run heavy checks through `nova-heavy-slot`.

```powershell
. C:/work/nova/nova-oracle-0.1.20-windows-x86_64/setup-env.ps1     # the leading dot matters
cd C:/work/alula

# The live service-store tests need a separate directory and explicit paths.
$storeDir = Join-Path $env:TEMP ("alula-store-tests-" + [guid]::NewGuid())
$env:ALULA_STORE_TEST_DIRECTORY = (New-Item -ItemType Directory $storeDir).FullName
$env:ALULA_STORE_TEST_PYTHON = (Get-Command python.exe).Source
$env:ALULA_STORE_TEST_BACKEND = (Resolve-Path tools/service_call_backend.py).Path

nova test src/service_calls --jobs 2 --timeout 600   # focused service-store check on Windows
nova test src --jobs 4 --timeout 600                 # all units (the heavy ones: machine_runner about 7 minutes, alula_tests about 3)
nova test src --jobs 4 --timeout 600 --strict-effects
powershell -File scripts/build-alula.ps1 -Test    # builds target/alula.exe and runs it on examples/ (alula test examples)
sh scripts/guards/run-all.sh                         # the guards: the marks of the Oracle workarounds, the border of the package, the former name, the copies of spec/, the imports of the implementations of the host (needs NOVA_STD_PATH)
sh scripts/accept-179.sh                             # the criterion of the host contract: the negative compilations, the test host, the guard, --strict-effects
python tools/check-alula-keywords.py --glossary <path>/state-machine-glossary.md   # the table of words, the samples and the dictionary (the glossary stays in the methodology)
python tools/check-alula-samples.py --glossary <path>/state-machine-glossary.md    # the two samples of the agent step against each other
python tools/check-alula-translation.py             # the English text of the specification against the Russian
python tools/migrate-alula-226.py --alula target/alula.exe <folder>   # move the files of 2.25 to 2.26 (tables, trees, libraries, tests)
python tools/migrate-alula-227.py --alula target/alula.exe <folder>   # move the files of 2.26 to 0.27 (headers, requirements, parties machine, hashes, trees, tests)
python tools/migrate-alula-228.py --alula target/alula.exe <folder>   # move the files of 0.27 to 0.28 (parties, keys, rerun column, words, hashes, trees); --selftest is its regression test
python tools/migrate-alula-230.py --alula target/alula.exe <folder>   # move the files of 0.29 to 0.30 (header line, section Tools, hashes, trees); --selftest is its regression test
python tools/migrate-alula-231.py --alula target/alula.exe <folder>   # move the files of 0.30 to 0.31 (header line, lambdas, hashes, trees); --selftest is its regression test
python tools/migrate-alula-232.py --alula target/alula.exe <folder>   # move the files of 0.31 to 0.32 (header line, hashes, trees); --selftest is its regression test
python -c "import subprocess,sys; out=subprocess.run(['target/alula.exe','migrate-registry','--from1','src/machine/registry72_v1.fixture'],capture_output=True).stdout; sys.exit(1 if b'\r' in out else 0)"   # the migrator stdout is byte-exact LF on every OS (0.33.1)
```

[Repository conventions](docs/norms/repository-conventions.md) cover file size, archives and acceptance.

Tests are `*_test.nv` beside the sources. The output of a unit must stay under 4 KB (item 20 of the notes), hence the short names of the tests.

### Release acceptance for shared profiles

Before releasing a supported profile, run its cross-runtime check on the exact release CLI and the matching Alula.js sources. For tree 0.35 this covers [Admission on `loadDecision`](examples/admission/README.md#release-check). It requires Python 3.11 or later and Node.js (tested with 24). Use the Alula.js repository or its source archive with tests.

```powershell
powershell -File scripts/build-alula.ps1 -Release -AlulaJs ../alula-js
```

On Linux, after building the CLI and running `alula test examples`, use the same release check directly.

```sh
python3 tools/test_ordered_comparison.py ./target/alula
python3 scripts/check-admission-release.py --alula ./target/alula
python3 scripts/check-admission-release.py --alula ./target/alula --alula-js ../alula-js
python3 scripts/check-admission-release.py --alula ./target/alula --corpus-035 --alula-035 ./alula-0.35.3 --alula-js ../alula-js
```

On Linux, use the bundled CLI release checks to run the examples, guards,
migration, Admission, the isolated executor probes and the live service
store checks on the same source tree. The checker also builds and runs
the five interprocess proofs (lock, admit, engine, executor and HTTP).
From the root with the release CLI built, load the pinned Oracle 0.1.20
through its `setup-env.sh`. Use Python 3.11 or later and the local Nova dependency
cache. On Selectel, run the builds and checker through `nova-heavy-slot`:

```sh
. /path/to/nova-oracle-0.1.20-linux-x86_64/setup-env.sh
nova-heavy-slot --targeted bash -c 'cd probes/file_identity &&
  nova build main.nv --toolchain clang --timeout 600 -o "$PWD/../../target/file-identity"'
nova-heavy-slot --targeted bash scripts/check-linux-release.sh target/alula /path/to/alula-0.35.3 \
  ../alula-js target/file-identity /path/to/existing-log-directory
```

The check records input identities, separate build and proof logs and an
exit status for each step in `results.tsv`. It compares the dependency
pins in the tracked probe locks with the package lock and verifies that
the locks are unchanged at the end. It continues collecting results
after a failed step and exits nonzero if any check fails.
The live store checks use separate temporary ledgers and disposable keys. Run the full plain and strict unit suites and
the consumer acceptance separately as required by the release project.

The Alula.js release check expects a refusal of format 0.38, so the release evidence holds three named runs. The first is the native check alone: the version of the CLI and 6 of 6 tests on the exact eight inputs; it prints that the cross-environment run was not made. The second adds the refusal of Alula.js, which counts only when its runner stops at `choose.alula.md` with the header 0.38 against 0.35 and its API (`loadDecision`) refuses the natively compiled tree of 0.38 while accepting the same tree with the single version 0.35. The third is the cross-environment run on the corpus of 0.35: its sources are read out of git at the commit of the pin, so it needs a repository with that history (a plain source archive fails) and the CLI of 0.35.3. A native pass is never reported as a cross-environment pass.

Keep the outputs and the commit IDs with the release evidence. A missing check or a mismatch blocks release. The ordinary `-Test` build and the source guards remain available without JavaScript. None of the commands publishes artifacts.

## The contract of the host

The text of the specification, section 7a (version 2.25, AL-130), word for word:

> **The host contract.** The host binds the implementations of tools one function at a time: `bind_pure`, `bind_volatile`, `bind_acting` — by the class of the function; at load every declared tool is bound (an unbound one is a load error). The class of an tool is told by the type of its environment: a pure one gets none, a volatile one gets an environment without write methods, an acting one gets a writable environment; the compiler checks it. Not proven by types: that the implementation does not use output, files, clock or network behind the environment, or capture outside mutable state; this is covered by the import guard, --strict-effects (partly) and the test host. The contract belongs to the host, not to the machine file: it cannot be written in a file.

The package gives the contract as code: [src/host/](src/host/README.md) (the host with the three bindings, the environments `ReadEnv` and `ActEnv`, the test host), `src/host_impls/` (the implementations, a separate module) and the guard `scripts/guards/check-impl-effects.py`. The load check against the declarations of a machine file belongs to the release (tasks 175, 181).

## Use as a dependency

After the v0.40.0 tag is published, add this entry to the consumer's `nova.toml`.

```toml
[dependencies]
alula = { git = "https://github.com/nv-lang/nova-alula", version = "0.40.0" }
```

and `import alula.machine.{...}`, `import alula.engine.{...}` and so on. The modules of the package are the ones in the table above; a consumer takes the library only (the tests of the
package are not compiled into the consumer). For a local checkout, use `alula = { path = "../nova-alula" }`.

## Toolchain traps

The known toolchain traps with workarounds (the uninterruptible `extern "C"` of No.2031, the pun consume-field of No.2039, the drain give-up code 70 of 0.1.9, the CRLF of the Windows stdout) are collected in [docs/toolchain-traps.md](docs/toolchain-traps.md); read it before writing timing-sensitive or FFI code.

## The marks of the Oracle workarounds

Every place that goes round a defect or a limit of Oracle carries `// ORACLE-WORKAROUND(N): ...`; the index is [spikes/env/workarounds.md](spikes/env/workarounds.md) (generated by
`python scripts/oracle-workarounds.py --index`, checked by `scripts/guards/check-oracle-workarounds.py`). The numbers of the items are those of the survey in the CrewHarness repository.

## Licence

`MIT OR Apache-2.0`: [LICENSE](LICENSE), [LICENSE-MIT](LICENSE-MIT), [LICENSE-APACHE](LICENSE-APACHE).
