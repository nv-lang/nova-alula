## 7. Tools and admissibility of classes

An **tool** is a function of the host that the machine calls: reading the world (a clock, files, a store, objects), parsing the text of a response, an external action. The machine file **declares** every tool it calls by a line of the section `## Tools` — without a body:

```
name(arg type, …) [<class>] [-> type]
```

The Russian notation is the same, `имя(арг тип, …) [<класс>] [-> тип]`; there are no words “tool” in the declaration. In the registry and below tools are also called primitives: “primitive” and “tool” mean the same. **The internal functions of the author** (with a body in the language, section 8) are always pure and have no class.

- **The class** is the word after the parameter list: `volatile` (Russian `изменчивая`) or `acting` (`действующая`); a pure function has no word. Three classes: **pure** (reads only its arguments, neither reads nor changes the world), **volatile** (the result depends on the world), **acting** (changes the world).
- **The result** `-> type` may be absent; for an acting function without a result this is the only notation.
- **There is no body**: a declaration is one line in a code block under the heading `## Tools`; an empty section is not written. A declaration outside a code block is a comment (a paragraph) and a check warning (1a).
- The last parameter may be a **named tail** `...name: Type` (3.1).
- **The name.** An tool occupies the call namespace (1a, namespace 11); its JSON name is the name in the host registry: for a non-Latin name it is built automatically (1a; `профиль_стороны` → `party_profile` by the glossary), and if the registry name is different it is set by a `## Names` row.
- **The call** of an tool is an ordinary `name(arg)` in any allowed place; the position of a call is defined by the class in the declaration (the table below). A call of an acting function without a result is a row action `name(arg);` (section 5). There is no separate call form: the former notation `call(name, …)` is a check error (“the former notation `call(name, …)` is an error; write `name(…)`; there is no transition period”).
- **Pre-declared** function `new_id()` is not written in the file (7a); the machine reads the time as `event.at` (the readable names of the engine, rule 11).
- In a **library** (section 9) tools are forbidden.

Pure functions over data may be written not here but in “Functions” (section 8); external remain text parsing, reading objects, time, closing a turn, effects and functions without a body in the source (below).

| Class (the word in a declaration) | What it does | The call `name(arg)` is allowed |
|---|---|---|
| pure (no word) | reads only its arguments, neither reads nor changes the world; machine data are passed to it as arguments | everywhere an expression is allowed, in conditions included |
| `volatile` | the result depends on the world — a clock, files, a store, objects; does not change the world (the former `reading`) | in the “Request” of an appeal, in `profile`, in the “On entry” of an operation, a fork and an end (in `let`), in “On accept” (in any position of an expression, 3.1) and in row actions; as `parse` of a party `machine` and the key `Check` of the property “Edits” (4.2); not in row conditions; `new_id` — only in `let` of the “On entry” of an operation (below) |
| `acting` | changes the world — machine data, objects, a buffer, an external action (the former `writing` and `irreversible`) | in the “On entry” of an operation and an end (including `let name = name(arg)`) and in row actions; not in conditions, not in the “Request”, not in `profile`, not in the “On entry” of a fork, not in “On accept”; a call of an acting function without a result does not stand in an expression or to the right of `let` — it is a row action `name(arg);`; in the “On entry” of an end it must be harmlessly repeatable by the host (an end is entered again, rule 22) |

**The check against the host registry at load.** The host keeps a registry of its tools: a registry entry is `name`, `parameters` with types, `result`, `class`, `reads`, `writes`, a note. At the load of a machine every tool declared in the file is checked against the registry: the name is found (by the JSON name of the declaration); the number and types of parameters; the result type; the class. A difference is a check error with the name of the function and the difference (an example of the text: “function write_status: parameter 2 in the file is int, in the registry str”); a function absent from the registry is an error; extra functions in the registry are allowed (the file declares only those it calls). The hidden reads and writes (`reads`, `writes`) are taken from the registry, not from the file: a declaration has none.

- `reads:` — machine data, objects, service records that the function reads hidden (not through arguments). These names enter the derived reads of the state at the point of the call (rule 11). For a pure function the column `reads` is empty (`—`): it reads only its arguments. For volatile and acting functions the column stays (in 2.24 this is narrow: narrowing `reads` to the world alone, with machine data passed as arguments, is a candidate, see the [changelog](alula-changelog.en.md), “Open items”).
- `writes:` for an acting function — the machine data that the function changes in place; the check “writes ⊆ data” counts it. For a volatile function — only service records of the engine (not machine data, not objects); the record names who reads it (the function or the turn mechanics) so that the dependence is visible (for example, the remarks of the form check for the turn “fix”).

**The execution of an acting function and rule 13 (the outbound queue).** An acting function is executed at once, when the step reaches the call, before the step is written; the repeatability when a step is repeated (an unfinished step is rolled back, rule 12) is a requirement on the host: execution after the step is written (a queue) is not implemented until a real host appears or the first double call. This is a departure from rule 13, not a norm; execution of irreversible calls as the last stage after writing is not a norm.

Example (pilots): the section `## Tools` of a machine file. The class stands after the parameter list, before `-> type`; `close_agent_turn` and `remove_unsound` have no result; `not_included_in` and `merge_unique` are pure (no class word); the three parse functions are one per role (below).

```
reply_validation() volatile -> ReplyCheck
close_agent_turn() acting
remove_unsound(number int>=1) acting
proposal_fingerprint() volatile -> str
proposal_changed_since_attempt() volatile -> bool
parse_witness_reply(result AgentReply) volatile -> []WitnessAnswer
parse_author_reply(result AgentReply) volatile -> EditResult
parse_lens_reply(result AgentReply) volatile -> LensResult
lenses_without_critical() volatile -> []str
not_included_in(findings []Finding, among []Finding) -> []Finding
merge_unique(first_list []Finding, second_list []Finding) -> []Finding
all_lens_findings(number int>=0) volatile -> []Finding
build_summary(number int>=1) volatile -> ?Summary
```

Example of the host registry for the same functions (pilots; `reads` and `writes` are only in the registry). For `reply_validation` the hidden reads and the write are named; for `remove_unsound` — the reads and the written data; `proposal_fingerprint` and `proposal_changed_since_attempt` — functions for a nested read and for `Edits` (4.2, 4.6); functions without a body of different classes, including the pure `not_included_in` and `merge_unique`, and `build_summary` (see below). The journal functions `journal_findings`, `journal_decision` are not in the registry: these are journal rows (4.7). The standard `new_id` (7a) is entered into the registry by the host itself.

```
| name | parameters | result | class | reads | writes |
| reply_validation | — | ReplyCheck | volatile | reply_text, reply_artifact, agent_request; objects: session files | service record “form remarks” (read by the turn “fix”) |
| close_agent_turn | — | — | acting | — | — |
| remove_unsound | number int>=1 | — | acting | lens_order, lens_findings, witness_answers | lens_findings |
| proposal_fingerprint | — | str | volatile | objects: proposal (not read — `unreachable`) | — |
| proposal_changed_since_attempt | — | bool | volatile | objects: proposal; service record: fingerprints of the attempt (written by the engine when the request is sent) | — |
| parse_witness_reply | result AgentReply | []WitnessAnswer | volatile | objects: reply artifact, proposal | service record: remarks of the excerpt comparison (read by the party return) |
| parse_author_reply | result AgentReply | EditResult | volatile | objects: reply artifact | — |
| parse_lens_reply | result AgentReply | LensResult | volatile | objects: reply artifact | — |
| lenses_without_critical | — | []str | volatile | lens_order, lens_findings, number | — |
| not_included_in | findings []Finding; among []Finding | []Finding | pure | — | — |
| merge_unique | first_list []Finding; second_list []Finding | []Finding | pure | — | — |
| all_lens_findings | number int>=0 | []Finding | volatile | lens_order, lens_findings | — |
| build_summary | number int>=1 | ?Summary | volatile | lens_order, lens_findings, lenses | — |
```

**`new_id`** (a standard tool of the language; the Latin name in the host registry and in JSON is `new_id`, a word of the word table, the kind `catalog`; the host implements it through `Uuid.v7()` with the time and randomness effects — this is a host detail). Without parameters, the result is `id` (section 2), class `volatile`, `reads` and `writes` are `—`; the result is non-deterministic: the value is issued by the engine. The non-determinism is removed like this (Start, section 4.5): the value enters a `let` binding and is fixed in the record of the step (saved together with the step); when a step is repeated (rules 12–13) it is taken from the saved value, not issued again. Therefore `new_id()` is allowed **only** in `let` of the “On entry” of an operation with the binding written into data by the row of the operation. A conservative decision: in the “Request” of an appeal it is not allowed even with `reads: engine` — the “Request” is evaluated again on re-entry and a new request (4.2, rule 12), and the value would change; in a fork, an end, conditions, actions, `profile` — also not (section 10).

Example (an illustration; the datum `session_id` is `?id`, initial `none`; a state not from a pilot; in the Russian form the state ОТКРЫТИЕ gets the JSON name `Opening` by the row `| ОТКРЫТИЕ | Opening |` of `## Имена`, the transliteration would give `Otkrytie`).

```
### Opening — operation
- On entry: let fresh_id = new_id()

| session_id = fresh_id | AgentTurn |
```

**A parse by role.** Each role of parsing a response has its own volatile tool: `parse_witness_reply` (the result `[]WitnessAnswer`), `parse_author_reply` (`EditResult`), `parse_lens_reply` (`LensResult`); a party `machine` names it in `parse:` without arguments (section 1). The check (section 10) compares the first parameter of the function with the `result` type of the party and the result of the function is the type of the response value, it is derived from its declaration and is not repeated in the record of the party (since 0.28 there is no type after `->` in `parse`). The hidden reads of each function are its own (the witness function also reads the proposal): the reads of a state include the reads of the parse function of its party. The former single function `parse_agent_reply(result, role)` with the table `by role {…}` in the registry and a text role literal in `parse:` are a check error (“since 2.24 — a separate function per role”), there is no transition period.

The other tools of the examples (`party_profile`, `role_context`, `close_for_writing`) are declared in the same way; the functions `add_usage`, `collect_usage` are not spelled out in the examples, their records are in the excerpts of the pilots. The hidden reads of `remove_unsound` are `lens_order`, `lens_findings`, `witness_answers`.

**A function without a body in the source** (decision of the methodology, 2026-10-19): a function that has no body in the source (in the automaton code only a signature) is written as a **host tool** with a class and a description by the tables of the primary source; it will become a function in the language when the body appears in the source (then the declaration is moved to `## Functions`). One rule for all such functions, pure or not; **the class is by the signature of the source**: a free function without `mut` and without `Objects` is pure (called as `name(arg)` everywhere); a method of machine data without `mut` or a function with `Objects` without `mut` is `volatile` (reads data or objects, changes nothing); with `mut` — `acting` (writes data, objects or a buffer, performs an external action); the former distinction of `writing` and `irreversible` is removed. This includes all such functions of the automata that the tables of “Meeting” call: pure — `merge_unique`, `not_included_in`, `has_critical`, `desirable`, `desirable_and_significant`, `desirable_and_significant_repeated`, `critical_and_significant_not_repeated`; `volatile` — `has_reviewer_questions`, `reviewer_questions`, `all_lens_findings`, `lenses_without_critical`, `build_summary` (the row of SummaryBuilding writes `summary[…]` by the result, the function itself does not change data), `proposal_changed_since_attempt`; `acting` — `remove_unsound` (writes `lens_findings`) and `count_in_model_tally` (the tables do not call it). The journal functions without a body (`journal_findings`, `journal_decision`, `journal_machine_data`) are written by the format as journal rows (4.7). The pilot count counts such functions as written as tools. Bodies are not entered into the automata by this.

### 7a. Standard tools, the host contract and journal codes of the language

The language names only what every host and every engine must provide; the rest the host registers itself (section 7), and the journal codes come from the tables of their owner (the journal of the methodology, the journal of the product).

**The standard tool** (pre-declared by the language, not written in a machine file; class `volatile`; without it an identifier cannot be written): `new_id()` (Russian `новый_ид()`) — `() -> id`, section 7 and the catalog (section 12). Time is not a function: the machine reads the stamp of the event `event.at` (an integer, milliseconds since 1970-01-01 UTC); it comes with the event and is the same when a step is repeated, so a step is reproducible and a test sets the time in the event itself. All other tools are the host's data: the methodology supplies its own (54 in the registry of package 0.3.2: agent step, meeting, session start, task runner), the product its own.

**The host contract.** The host binds the implementations of tools one function at a time: `bind_pure`, `bind_volatile`, `bind_acting` — by the class of the function; at load every declared tool is bound (an unbound one is a load error). The class of an tool is told by the type of its environment: a pure one gets none, a volatile one gets an environment without write methods, an acting one gets a writable environment; the compiler checks it. Not proven by types: that the implementation does not use output, files, clock or network behind the environment, or capture outside mutable state; this is covered by the import guard, --strict-effects (partly) and the test host. The contract belongs to the host, not to the machine file: it cannot be written in a file. The path tree of the host may be a forest of independent mounting points (П-2а): with several points the point name is the first segment of a path, with one point the previous grammar holds; this is a property of the host, not of the language — the format and the tool signatures do not change with the points.

**Service records.** The host keeps the records of its services in a table of its registry (`## Services`) — the **host registry profile of the package `alula-services/1`**: a named, versioned format of host data (a three-column table; checked strictly at load). The package reads the table `id | input | result` (Russian `ид | вход | результат`): `id` is the id of the party of a machine (`address`), `input` is a record of the registry types (its fields are the request fields of the appeal), `result` is the result type (any registry type; the response text is read by the codec, by `parse` — by the result type of the function). The row carries the contract only: the transport (endpoint, method, headers, idempotency) is not a registry column but a binding of the host — the host keeps a bundle of bindings and selects exactly one compatible binding by the exact `id` before the run; the language does not read the transport, compilation needs the contract, not the binding. The former seven-column form is refused at load with a diagnostic of the new form. The record is found by the `id` of the party; a party `machine` names the record of the called machine in the kind cell — the lookup key is different. No record — the party does not load. The types of the record that the contract uses come into the machine tree, so the data and the result of the machine may name them. The binding (endpoint, method, headers, secrets) enters the build through the host bundle; `contract_id` holds the kind of the party and the types with the registry set qualification (a `Finding` of the set `runner` and a same-named type of the main set are different types with different `contract_id`s, even when the declarations are byte-identical): changing the binding behind the same identifier changes the build, not the contract. The `parties` projection of the manifest carries a fifth key `contract_types` (the set-qualified contract types) for a `service` party, and the former four `{name, kind, inputs, result}` for the other kinds.

**Journal codes of the language** — the codes written by the format itself, by the library “Pause” and by the engine; a host does not redefine them. (a) the format: `signal_passed`, `input_rejected`, `machine_error`, `machine_data`, `fork_no_match`; (b) the library “Pause”: `human_stop`, `pause_by_parent_stop`, `cancel_discarded_foreign_request`, `cancel_discarded_already_replied`, `request_cancelled`, `cancel_parse_no_match`, `human_continue`, `parent_continue`; (c) the engine: `machine_started`, `event_accepted`, `reply_discarded`, `request_ordered`, `request_sent`, `request_repeated`, `request_closed`, `cancel_ordered`, `cancel_sent`, `cancel_without_request`, `snapshot_ordered`, `machine_finished`, `engine_resumed`, `signal_ordered`, `machine_defect`, `event_ignored`, `event_unknown`, `event_malformed`, `answer_held`, `answer_replayed`, `answer_edited`, `form_returned`. The parameters and text templates of these codes are in the journal table of the language in the package; codes of the methodology and of the product are not in this list.

**The library `contract`.** It is built into the language and included implicitly: it is not written in `## Includes`, it has no file (section 9). It names what every host and every engine gives to a machine; its names are visible in the machine without a prefix.

- **Types.** `FailCode` (Russian `КодСбоя`) is an enumeration of failure codes with values for the journal: `NoResult` = `no_result`, `ModelRefused` = `model_refused`, `ConnectionLost` = `connection_lost`, `FormNotFixed` = `form_not_fixed`, `Timeout` = `timeout`, `StoppedByHuman` = `stopped_by_human`, `CeilingReached` = `ceiling_reached`, `Cancelled` = `cancelled`, `MaxTokens` = `max_tokens`, `MaxTurnRequests` = `max_turn_requests`. A machine need not declare `FailCode` (a repeated declaration is an error: the name is taken); a product adds its own codes by its own library, not by extending this enumeration. `DecodeOutcome(T)` (Russian `ИсходДекодирования`) is a built-in enumeration with fields and a type parameter (the type parameter machinery is the one of the catalog signatures, section 12): the form `Accepted { value T }` and the form `Rejected { path str, reason str }`; the value is given by the catalog function `decode` (section 12). A machine need not declare it (a repeated declaration is an error: the name is taken).
- **Engine data.** `call_request_id` (`str`, initial `""`: the identifier of the request by which the machine was started) and `open_requests` (`[]str`, initial `[]`). Only the engine writes them; a write to them from a table row, from “On accept” or from an acting function is a check error; they can be read by name. These data have no column `writes`.
- **Party events.** `response`, `failure(code)`, `part(fields)` and `timeout` (4.3). A `part` is a piece of the response that a party sends before the response: `part`, `part(name)` or `part { field, field: name, … }`. The type of a part is an ordinary type of the machine or of a library (`ResponsePiece { content str }`); what a party sends is named by the column `parts` in `## Parties` — by the pattern of the column `signals`; a part outside this column is a check error. A part without a row in the current state is dropped, like a superfluous party signal (rules 14, 17, 19). The silence timeout (4.2) is counted anew on every arrived `part` of the party.
- The words `part` and `timeout` and the action `party` are words of the language ([word table](alula-keywords.tsv)), not words of a product.

### 7b. Boundary between the machine, engine and host

**Facts and decisions.** A fact can be established from its source independently of the selection rule. A decision determines what to do with the facts. For example, the number of waiting tasks and the number of free slots are facts. The machine chooses whether to request a reservation, defer the task or finish processing. The host must neither duplicate the transition conditions nor pass a preselected action as an observation.

When all facts for one decision are available, supply a coherent snapshot as machine input and select a fork row. For independent events that may arrive later, use signals under the rules of the relevant party. Each such event has meaning when it arrives. Splitting one snapshot into free-input flags and a final decision signal risks combining observations from different times. This is design guidance. The number of signals does not determine machine validity.

**External action.** The host checks authority and the current identity and version of the target when acting, correlates the action with a specific attempt and confirms the outcome from the external source. A positive machine decision still requires the host to check write preconditions. If a response is lost, the outcome remains unknown until reconciliation or explicit resolution under the call protocol. An applied transition alone does not confirm an external effect. The machine chooses the next step on a confirmed outcome or a conflict.

The machine describes row selection, actions and transitions. An executed `same` row counts as a transition even if no data changes. If no free-input row matches, no transition occurs. These rules apply regardless of delivery. An event already accepted and held for handling under the machine rules keeps its place in the queue.

The engine reports the handling outcome. Free input by itself requires no wait identifier. Use addressing when a sender responds to a specific opening and a late response could reach the next one. If the host checks the opening in the same serialized operation that applies the transition, the address can remain entirely with the host. A wait address, if the API provides one, belongs to one opening in one instance. Recovery continues the same wait, and re-entry opens a new one. An addressed signal with a stale address is declined before row selection, with no fallback to ordinary free input.

The host authenticates the sender, determines the logical event key and maintains durable deduplication and receipt history. It commits the decision, state and outgoing intents together and acknowledges delivery after commit. A delivery key identifies a specific transport obligation. A logical event ID or wait address must never be substituted for that key, including during recovery. The basic engine step does not accumulate receipt history for new APIs. The existing `submit_event` admission ledger retains its contract without adding receipt storage.

Acceptance of a new input API covers an old snapshot, a self-transition without actions, a stale address after re-entry, a lost acknowledgement and recovery. Two senders with identical local IDs must remain distinguishable. Ordinary transport input retains its acknowledgement. A direct call with a logical ID creates no acknowledgement, even after recovery.

**Open requests of the engine.** The Nova engine hands its open requests to the host: `Engine.open_request(id)` returns the request with that identifier, or `None` when the identifier is unknown or its request is closed; `Engine.open_requests()` returns an independent list in the order of opening. Both give the same answer before and after a restart. A request that a committed step cancels before its first send is not sent: the dispatch sends the cancel alone and writes no line `request_sent` for it; the requests of other parties and the ordered signals go out as they were.

## 8. Functions, constants, parameters

**A function** is a pure function of the author (the internal author functions, with a body in the language, are always pure and have no class; the external host functions are in section 7), its body is one of two (as in Nova): `name(arg type, …) -> type => expr` is a body of one expression; `name(arg type, …) -> type { let name = expr; …; expr }` is a block body: zero or more bindings `let name = expr;` and lastly one expression, its value is the value of the function. `=>` and `{ … }` are not combined: `=> {` after a header is a check error; after `=>` stands one expression, a multi-line one included (`if … { … } else { … }`, `match … { … }`), and `{` after the result type always opens a block body, so a record copy as the whole body is written in parentheses: `=> ({ ...r, field: expr })`; an empty block body is an error. A `match` branch is the exception, as Nova's `match` arm: `alt => expr`, `alt => { let …; expr }` included (3.1). A “function” without a qualifier in this specification is an author function; the functions of section 12 are catalog functions. Arity 0 is allowed; there is no recursion. A constant is a named value with a type. A parameter is a default value and a project override (`project.<key>`).

Example (pilots; `usage_event` instead of the event function of the code, a tuple key; `yes_no_word` — for the values of journal parameters, 4.7; `merge_unique` is a host tool: it has no body in the source, section 7).

```
sum_ints(a ?int, b ?int) -> ?int =>
  if has(a) && has(b) { (a ?? 0) + (b ?? 0) } else { a ?? b }

yes_no_word(b bool) -> str =>
  if b { "yes" } else { "no" }

usage_event(u Usage) -> JournalEvent =>
  journal_event("agent_usage", session: u.session, result: u.result, model: u.model.id,
                input: text(u.tokens.input), output: text(u.tokens.output), reasoning: text(u.tokens.reasoning),
                cache_read: text(u.tokens.cache_read), cache_write: text(u.tokens.cache_write), cost: text(u.cost))
```

**Libraries.** Functions common to several machines lie in an included file — a library (section 9) — and are included by a subheading of the section `## Includes`. A library may carry only `## Functions`, `## Types` and `## Constants` (the example is “cycle_arithmetic”, section 9); names from it are visible in the machine without a prefix.

## 9. Libraries

A library (rule 36) is an included file of the format `library`; the former “fragment” and “functions file” are its special cases. A library carries what several machines share: functions, types, constants and, if needed, data, common events and states.

**The file.** The header `# Library: <Name>`, list items `- library: <latin_name>`, `- alula_version: 0.28`, optionally `- language: ru`/`en` (1a). Sections in order, **all optional**, an empty section is not written: `## Parameters`, `## Requires data`, `## Requires parties`, `## Requires ends`, `## Types`, `## Names` (1a), `## Constants`, `## Data`, `## Functions`, `## Common events`, `## States`. `## Tools` are forbidden in a library (neither as a declaration nor as a call, the standard `new_id` included); there is no `## Includes` in it: a library does not include other libraries (there are no cycles by construction).

**Parameters** — a table `name | type | comment`. The type is an ordinary type (section 2); a closed set of words is written right in the type: `"mechanics" \| "without_return_to_send"`. There are no special kinds of parameters, a parameter is a value of an ordinary type: a party signal is a parameter of type `str` (a parameter name in the signal position of an event, `signal(halt_signal)`, is checked against the column `signals` of the party), a list of names of nested machines is `[]str`, a list of words is a literal set; a note for the reader is a `//` comment, not a parameter. Parameters are local constants of the library: in its text they are read by name (`halt_signal`), without `<…>`, and cannot be changed. An include names the value of every parameter; an omitted parameter, an extra parameter and a value of a wrong type are a check error.

**Requires** — what the library takes from the head machine; three sections, each optional. `## Requires data` — a table `name | type`: the data of the head machine that the library reads or writes; the type is an ordinary type of a datum of the machine. `## Requires parties` — a table in the form of `## Parties` (`name | kind | signals`, there are no columns `setting`, `parse`, profile and counter): the parties of the machine whose signals the library accepts; the kind is the same, and the signals named by the library are among the signals of the party of the same name in the machine. `## Requires ends` — a table `name`: the names of the ends of the machine (`Halted`, `Errored`) that the library uses. The types are checked for compatibility when the library is compiled (against these types, without a machine) and at the include; the existence of the name, the kind and signals of a party and the type of a datum in the machine — at the include; a mismatch is an error with a clear text (“library X requires the datum `name` of type …; the machine has none” or “… the machine has type …”; for a party and an end — “requires the party/end `name`”). The former single `## Requires` is an error with a hint (“since 0.27 three sections”). A library does not write into the data of the machine for the sake of its own values: it has its own data and enumerations for that, and the machine reads them with the instance prefix (so “Pause” keeps its own datum `reason` of type `PauseReason`, the machine reads `Pause.reason`). There are no names of parameters inside a type in `Requires data`. Every reason of the enumeration of a library that the machine gets through the end `Halted` must be named in the rows of `## Output` (section 10).

**Visibility.** The functions, types and constants of a library are visible in the machine without a prefix (`PauseReason.Halted`, `FailCode.NoResult`); a coincidence with a local name or with a name from another library is a check error; functions, types and constants do not use the parameters and the data of the library (they are the same for any instance; the needed value is passed as an argument) — otherwise an error when the library is compiled. Data and states carry the instance prefix: `Pause.previous`, `Pause.reason`, `To: Pause.Pause`. The default instance name is the name of the library (`# Library: <Name>`); `- As:` in the include sets another (the former `- Name:` is an error with a hint “since 0.28 — `- As:`”). In the text of the library itself its data, types and states are written without a prefix. A library with states and common events is included once.

**The include.** In `## Includes` — a `###` subheading per library (the name is the name of the library), key lines and a table of parameter values:

```
## Includes

### Pause
- File: libs/pause.alula.md
- Hash: 650274bc1573
- As: Pause2             // optional

| parameter | value |
|---|---|
| halt_signal | "halt" |
```

- **File.** A path relative to the machine file; if not found there — searched in the folder of the `--lib` option or of the project setting. Only the library `contract` (7a) is built into the language: it is included implicitly, neither `File` nor `Hash` is written for it.
- **The English twin.** A library in Russian has a twin in English beside it: the name with `.en` before `.alula.md` (`libs/pause.alula.md` ↔ `libs/pause.en.alula.md`). A translation of a machine into another language (`alula convert --language en`) translates all its libraries too: it writes the twins beside, and in the translated machine it puts the path and the hash of the twin; if a library is not available for translation, it is an error with the list.
- **Hash** — the first 12 signs of the SHA-256 of the file content in UTF-8 after normalization: a leading BOM is dropped (a file with and without a BOM give one hash); line breaks are LF (CRLF and a lone CR are replaced by LF); trailing spaces and tabs are removed from every line; at the end of the file there is exactly one LF (empty lines at the end are removed, a missing LF is added); the 12 signs of the hash are hexadecimal, in lowercase. The normalization is unambiguous: a file without a final LF and a file with it give one hash. There is no library version in the include — the hash replaces it; a mismatch of the hash is a check error, not a warning.
- **The table of values** names all parameters of the library; a value is an expression of the type of the parameter, a literal included.
- The states, events and data of a library enter the machine and are not repeated in its sections: in `## Includes` there are **only** subheadings with keys and tables (prose is a check error); in `## States` writing the heading of a library state (`### Pause — appeal`) is forbidden — a repeat of a state that the library brought is an error (“declared twice”). There is no reference section with an expansion of a library: what it brings (parameters, requirements, data, events, states) is described by its file; in the section `## States` of a machine a paragraph-reference (prose, 4.1) stands if needed.
- **The old form.** An include line `functions: <name> version <N> hash <hex12>` and an include of the form `Pause(…)` are an error with a hint (“since 2.26 — a subheading `### Name` in `## Includes`”).

Includes of the pilots. “Agent step” has one library, “Meeting” two (the hash of the second is an example below; the hash of `Pause` is the value of version 0.28, the line `- alula_version: 0.28` is part of the hash, so it changes with every version of the format):

```
## Includes

### Pause
- File: libs/pause.alula.md
- Hash: 650274bc1573

| parameter | value |
|---|---|
| halt_signal | "halt" |
| nested | [] |
| request_cancel | "stop_transport_turn" |
| reentry | "nothing" |
// write right: files that the agent edits; the pause does not touch their rights
```

```
## Includes

### Pause
- File: libs/pause.alula.md
- Hash: 650274bc1573

| parameter | value |
|---|---|
| halt_signal | "halt meeting" |
| nested | ["agent_step"] |
| request_cancel | "without_return_to_send" |
| reentry | "requests_from_to_send" |

### cycle_arithmetic
- File: libs/cycle_arithmetic.alula.md
- Hash: 1ecb918aebe0
```

An example of a library of functions (“Meeting”: the arithmetic of a cycle is common to the meeting and the cycle check). The hash is the SHA-256 of the given file (12 signs): of the text of the block from the header line `# Library: cycle_arithmetic` to the closing fence after the normalization (above); it differs from the hash of the Russian sample because this file is in the English form and contains the line `- language: en`. The hash is the value of version 0.28.

````
# Library: cycle_arithmetic

- library: cycle_arithmetic
- alula_version: 0.28
- language: en

## Functions

```
ceiling_reached(pass_number int>=1, origin int>=1, limit int>=0) -> bool =>
  (pass_number - 1) - origin + 1 >= limit
```
````

**Closed sets of words of the parameters of “Pause”.** A value outside the set named by the type of the parameter is a check error. The effect is named formally and applied where indicated. “COMMON N” and “PAUSE N” are the N-th row of the table of common events and of the table of the state PAUSE in order (in order).

| Parameter | Word | Effect | Where it acts |
|---|---|---|---|
| `request_cancel` | `"mechanics"` | cancelling the open requests without an accepted response — only contract mechanics (requests to a human are closed); the parties of the cancelled requests of a set are returned to `to_send` (rule 18) | `cancel_open`: COMMON 1, 2 — except `nested`; COMMON 5 — all open ones, including the nested ones (the signal “cancel” went to them a row earlier), as the engine code and the library text |
| `request_cancel` | `"without_return_to_send"` | as `"mechanics"`, but the parties of the cancelled requests of a set are not returned to `to_send` (the library text: “by the pause”); in “Meeting” the Lenses requests are nested, COMMON 1, 2 do not cancel them, there is nothing to return | only COMMON 1, 2 (the pause); in COMMON 5 the word does not act: the parties of the set are returned to `to_send` by rule 18, like `cancel_open_without_accepted(false)` of the engine |
| `request_cancel` | `"stop_transport_turn"` | as `"mechanics"`; besides that, the turn at the agent transport is stopped; closing the held turn is not an effect of the parameter: it is done by `close_agent_turn()` in the ends of the machine | `cancel_open`: COMMON 1, 2, 5, as for `"mechanics"` |
| `reentry` | `"nothing"` | re-entry into the saved state — only by rule 12 (a new request if there is no accepted one for it) | `To: previous` (PAUSE 1, 3) |
| `reentry` | `"requests_from_to_send"` | after re-entry into the appeal of a set, the requests go to the parties listed in `to_send` | the same |

The definition of the “Pause” library in the format. Composed from the expansion in the “Meeting” pilot and the text of [archive/state-machine-pause-states.md](https://github.com/unitcraft/ai-dev-methodology/blob/main/state-machines/archive/state-machine-pause-states.md); the file itself in the format was not checked by a pilot, its comparison with the text of rules 23, 24, 35 is by rows. There is no library file in Alula (`*.alula.md` with the header `# Library: Pause`): the definition below is a sample, the include is not resolved by the methodology scripts (see the [changelog](alula-changelog.en.md), “Open items”). Features of the definition: `halt_signal` is a parameter, read by name; the events from a parent are `signal(…)`; the reasons of the stop are its own enumeration `PauseReason` and its own datum `reason` (the library does not write into the data of the machine, the machine reads `Pause.reason`); `pass(nested, …)`; COMMON 6 is `machine_error`; in the “Request” of PAUSE `require(previous)` (the field is visible only to the party, the rows of PAUSE read the datum `previous`, 4.2); COMMON 5 is `cancel_open` without an exception, as the code and the library text; returning the parties of a set to `to_send` in COMMON 5 is rule 18, for any value of `request_cancel`; `call_request_id` and `open_requests` are engine data of the library `contract` (7a), `human_words` is not entered into the table (section 2).

````
# Library: Pause

- library: pause
- alula_version: 0.28
- language: en

## Parameters

| name | type | comment |
|---|---|---|
| halt_signal | str | the party signal of the party "enhanced" by which the machine stops |
| nested | []str | the names of the machines to which the signals of the chain go (rule 35, item 8) |
| request_cancel | "mechanics" \| "without_return_to_send" \| "stop_transport_turn" | the effects: the table of section 9 of the specification |
| reentry | "nothing" \| "requests_from_to_send" | the effects: the table of section 9 of the specification |

## Requires parties

| name | kind | signals |
|---|---|---|
| enhanced | enhanced | continue { human_word str, author str, source str }, halt_signal |

## Requires ends

| name |
|---|
| Halted |
| Errored |

## Types

```
PauseReason enum
  | Halted = "pause_halt"
  | Cancelled = "cancel_request"
```

## Data

| name | type | initial |
|---|---|---|
| previous | ?State | none |
| reason | ?PauseReason | none |

## Common events     // parsed before the rows of the states (rule 23)

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(human_stop { human_word, author, source }) | !end(state) && state != Pause | journal("human_stop", author: author, source: source, event: event.id)<br>previous = state<br>pass(nested, stop)<br>cancel_open(except: nested) | Pause |
| signal(parent_stop { id }) | !end(state) && state != Pause && id == call_request_id | journal("pause_by_parent_stop", request: id, event: event.id)<br>previous = state<br>pass(nested, stop)<br>cancel_open(except: nested) | Pause |
| signal(cancel_request { id }) | id != call_request_id | journal("cancel_discarded_foreign_request", request: id, event: event.id) | same |
| signal(cancel_request { id }) | id == call_request_id && end(state) | journal("cancel_discarded_already_replied", request: id, event: event.id) | same |
| signal(cancel_request { id }) | id == call_request_id && !end(state) | journal("request_cancelled", request: id, event: event.id)<br>reason = PauseReason.Cancelled<br>pass(nested, cancel)<br>cancel_open | Halted |
| signal(cancel_request { id }) | else | machine_error("cancel_parse_no_match") |  |

## States

### Pause — appeal
- Party: enhanced
- Request:

| request_field | expression |
|---|---|
| previous | require(previous) |
| call_request_id |  |

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(continue { author, source }) |  | journal("human_continue", previous: text(require(previous)), author: author, source: source, event: event.id)<br>pass(nested, continue) | previous |
| signal(halt_signal) |  | reason = PauseReason.Halted<br>pass(nested, halt) | Halted |
| signal(parent_continue { id }) | id == call_request_id | journal("parent_continue", previous: text(require(previous)), request: id, event: event.id)<br>pass(nested, continue) | previous |
| signal(parent_halt { id }) | id == call_request_id | reason = PauseReason.Halted<br>pass(nested, halt) | Halted |
````

- The signals “continue” and “halt” (and those from a parent) outside Pause are superfluous signals: the engine drops them with a journal entry (rule 17).
- `To: previous` leads by re-entry into the saved state (rule 12; the parameter `reentry`); `previous` is not written in this (rules 13, 24).
- JSON names of the library (1a): the datum `previous` and the engine data (`call_request_id`, `open_requests`) are readable names of the word table; the JSON names of the machine signals are named by glossary version 11 (section 2.16): `стоп человека` → `human_stop`, `стоп от родителя` → `parent_stop`, `отмена_запроса` → `cancel_request`, `продолжить от родителя` → `parent_continue`, `остановить от родителя` → `parent_halt` (the English example above uses them); the signal fields — `слово_человека` → `human_word`, `автор` → `author`, `источник` → `source`, `идентификатор_запроса` → `id` (sections 2.9, 2.12 of the glossary); they and the parameters of the library are built by the rule of 1a by the library file, overrides — by its section `## Names`; machine signals are a separate namespace (1a), the library states enter the state namespace of the machine (with the instance prefix, as in the machine).
- The bindings of the library rows (`human_word`, `author`, `source`, `id`) are internal names (1a): their Russian names are set by the Russian library file, they are not in the word table. A machine datum with such a name is a check error (4.3).
- The words of a human (`human_words`) are a store of rule 31, written by the contract mechanics (rule 19); it is not entered into the “Data” table (section 2) and is not included in `all_data`; it is not in the rows. `open_requests` is engine data of the library `contract` (7a): it is read by `pass` and `cancel_open`; neither the machine nor the library repeats the row (section 2).

## 10. Table checks

The word table and the language: the `ru` and `en` words of the table [alula-keywords.tsv](alula-keywords.tsv) are unique within a kind; the `language` line ∈ {`ru`, `en`}; the header language matches the declared one; a keyword not of the file language is an error with the line number of the first foreign word (1a); the script [tools/check-alula-keywords.py](../tools/check-alula-keywords.py) checks the table (the kinds of words, including `operator`), compares the sample machines with it and checks in them the operator signs (ASCII only), the JSON names (the automatic name; the section `## Names` — a redundant row, a name not declared, a repeat, a non-Latin JSON name; a collision in a namespace; a mixed word; parentheses after a name) and the glossary hash; [tools/check-alula-samples.py](../tools/check-alula-samples.py) compares the JSON names of the declarations of the two “Agent step” samples.

The extension of [check-tables.py](https://github.com/unitcraft/ai-dev-methodology/blob/main/state-machines/check-tables.py): names of fields, types and states; a name read by a row exists and is allowed (in the “Request” — the names named by its table); the reads of a state are derived (from the expressions of the rows, the “Request”, the “On accept”, the “On entry” and the `reads` lists of tools, for ERROR — `all_data`) and shown in the report, they need not be declared; a write only into declared data (including the `writes` of acting functions), a write from a table into engine data (the party attempt counters, `open_requests`, `call_request_id`) is an error; a line `Reads:` is an error with the hint (“since 2.26 the reads are derived”); the bounds `int>=n`, `non_decreasing` and `<=`; reachability of states; completeness of forks: the `else` row is not required, an uncovered fork leads to ERROR with `fork_no_match` (4.1); after a proven exhaustion (an enumeration without fields at its forms, a literal set — all values named) a written `else` is a warning; exhaustion of the “Output” taking `Except` into account; the values of `To`; appeal events ⊆ machine events; party signals: the signal of an event of an appeal row ∈ the list of signals of the appeal's party, every signal of a party is used (a signal with no row in the current state is not accepted by a row and is discarded, rules 14, 17, 19); `failure(reason in …)` ⊆ `FailCode` from the library `contract`; the class of an tool (by its declaration) is allowed in the call position; literal sets (the inclusion of the computed set, a value outside the set is an error, `match` over a set is exhausted, 3.2); a literal of the type `id` is of UUID format; `new_id()` only in `let` of the “On entry” of an operation, and the binding is written by the row of the operation (section 7); an event field binding does not coincide with data (together with the data of libraries, after substitution); for an appeal without a `Request` line the rows, “On accept” and “Idle term” read no data; a full_map; the types `T`/`?T`; the journal: code ↔ the methodology template table or the product table, a product code does not repeat a methodology code (section 5), parameter names ↔ template (`fork`), the values are `str`; enumeration values are `[a-z][a-z0-9_]*`; JSON names (1a): the final JSON name (a `## Names` row, otherwise the automatic one — glossary, transliteration) is Latin; a `## Names` row that changes nothing is the error “redundant row”; a row for a name that is not among the declarations of the file (internal, readable, a typo) is an error; a name repeated in `## Names`; a non-Latin JSON name of a row; parentheses after a name in a declaration are an error (parentheses are removed); the JSON names of one namespace are distinct (the namespaces — 1a: states together with library states; data; input fields; types; the fields of one record or form; the forms of one enumeration with fields; the elements of one enumeration; the signals of one party; the fields of one signal; machine signals; tools; parameters, constants and setting names), different namespaces do not interfere, journal codes are in no namespace; a word of a name that mixes Cyrillic and Latin is an error; the hash of the normative part of the glossary equals the hash the format names (`glossary hash`, 1a), otherwise the error “the glossary changed without a format change”; the reference script [tools/check-alula-keywords.py](../tools/check-alula-keywords.py) checks the namespaces it sees in the declarations (states together with the state of the “Pause” library, data together with the JSON names of the contract and library data — `previous`, `call_request_id`, `open_requests`, `reason`, `to_send`, `human_words`, — input fields, types, fields, forms, elements, signals and their fields, tools, setting names), and does not check constants and parameters (namespace 10) and the machine signals of the library — that is a check of the product's translator; the reasons of the library `Pause` are covered by the rows of `## Output`; no engine and envelope data in the reads of conditions (rule 31); `Initial state` is named; party identifiers are Latin and distinct; the JSON names of states are Latin and distinct; `Idle term` reads only the names of `Request`; an empty cell “expression” of `Request` — the field name is readable by the “Request” expressions (a datum, a constant, a parameter, a readable name), otherwise an error; an explicit expression equal to the field name is a warning (4.2); `parse` is a volatile tool with the single parameter of the type `result` of the called machine (the type of its result is the type of the response value, it is not written in the party record), `response: Form` — only for an enumeration; `Edits` and `Check` are written together; `Check`: the function is a volatile tool without parameters, the result `bool`, the datum is written in the “On accept” of the state; a write by the path `name[*].field` is compared with the mark `non_decreasing` by the template `[*]`, a write from a row into a party counter field is an error; “Parties”: the column `counter` is named for every party except a party of the kind `free_input` (only `—` in its cell, a number there is an error; `—` at a party of another kind is an error), the datum is made by the loader (`int>=0`, `non_decreasing: yes`), a row for it in `## Data` is an error (the name is declared twice); an appeal to a party of the kind `free_input` has no `Request`, `Set`, `Idle term`, `Edits`, `Form returns` and no events `response`, `failure` — the constructs of gates and requests; `result` is named for every party, the form of the event `response` belongs to the `result` type of the party (the result of `parse`), the signal of the event `signal` of a party belongs to its column “signals”; `open_requests` is declared once; a `failure` outside the state's list is brought to `NoResult` (4.3); `require_non_empty`: the argument is a set with `""`; the codes of the journal of the table format are in the template table (the subsection “Events of the table format” of the journal file).

- **Formatting**: a state key line (4.1) without the marker `- ` is an error; a warning — a table standing right next to a list item or to another table (without an empty line) also warns. Prose: a line that begins with a word from the list of keys (4.1) and a colon without the marker `- ` or with a typo in it (`-Party:`, `– Edits:`) is an error, otherwise the typo would remain a silent comment. The other prose causes no checks. A paragraph: a text line pressed against a table, a heading or a list without an empty line is a warning. A declaration (`type`, `fn`) outside a code block is a warning. The file extension is checked only by this script.
- **The call namespace** (1a, namespace 11): a name of a function or an tool (as written, the English name by 1a, for an tool the JSON name) that coincides with a word of a catalog function in either language or with `range` is an error; the name `новый_ид`/`new_id` (the standard tool, also a word of the kind `catalog`) is not compared with the catalog words; an author function named as an tool is an error.
- **Parties `machine`**: the name of the called machine is in the host registry (call protocol); the fields of the `Request` of an appeal to the party are exactly the `## Input` fields of the called machine (names, types of expressions by section 2); the result is read with the type `- Result:` of the called machine, the first parameter of the function `parse` is the type of this result; the form `machine name(input Type, result Type)` is an error with a hint (“since 0.27 the types are taken from the called machine”).
- **Parties `agent`**: a `parse` at the kind `agent` is allowed (section 1); the single parameter of its function is `str` (the original text of the response), the type of the response value is the result of the function declaration; at the other kinds, except `machine` and `agent`, a non-empty `parse` is an error, as before. A call of `decode`: the expected type of the call site is `DecodeOutcome(X)`, and the type `T` is `X`; a site without an expected type or with a type of another form is the error “the type of the decoding is not derived” (section 12).
- **The record of 0.27**: `machine_version: alula-…` and any non-integer `revision` is an error (“a revision is an integer”); `machine_version` and `format` in the header is an error with a hint (“since 0.27 — `revision` and `alula_version`”); `format: "machine/2"` and `version` in the JSON of a tree is an error with a hint (“since 0.27 — `kind` and `revision`”); the single `## Requires` of a library is an error with a hint (“since 0.27 three sections: `## Requires data`, `## Requires parties`, `## Requires ends`”); `machine name(input Type, result Type)` is an error (“since 0.27 the types are taken from the called machine”).
- **The record of 0.28** (errors with hints, there is no transition period): `human or agent by setting <name>(result …)` — “since 0.28 the gatekeeper is the kind `gatekeeper`, the setting is the column `setting`”; `machine <name>; parse: <function> -> Type` — “since 0.28 parse is a column, the type is taken from the function”; `human(result …)` with `—` in `counter` — “since 0.28 — the kind `free_input`”; a second key after `;` in a key line (`; set: …`, `; check: …`) — “since 0.28 keys one by one in an item”; `rerun` in “To” (`NAME, rerun`, `same, rerun`) — “since 0.28 the mode is the column `rerun`”; `full map` — “since 0.28 — `full_map`”; `; ` between actions in a cell — “since 0.28 the actions are separated by `<br>`”; `- Name:` in an include — “since 0.28 — `- As:`”; `Initial state: NAME` without the marker `- ` — “since 0.28 — a list item”; a destination word (`same`, `previous`, `preparation_return`) as a state name — an error (“a destination word cannot be declared as a state name”); a number in `counter` and rows `response`, `failure` at a party `free_input` — an error; an empty `setting` at `gatekeeper`, a non-empty `setting` at another kind, a non-empty `parse` at a kind other than `machine` and `agent` — an error; a value of the column `rerun` other than `yes` and empty — an error; a space in a code keyword (1a) — an error.
- **The record of 2.26**: the line `Reads:` and the column `reads` in `Request` are an error with a hint (“since 2.26 the reads are derived”); the column `writes` in `## Data` is an error (“since 2.26 there is no column `writes`”); the column `№` in transition rows and `## Ends` are an error (“since 2.26 `## Output`, rows without `№`”); `—` as an empty cell of a condition, of actions and of `Request` is an error (“since 2.26 an empty cell”); an include line `functions: …` and `Pause(…)` are an error (“since 2.26 a subheading `### Name`”); the section `## Obligates` is an error (“since 2.26 `## Requires`”, since 0.27 — three sections `## Requires …`); `external fn` before a declaration in `## Tools` is an error (“since 2.26 there are no words `external fn`”); the word “fragment” in a header is an error (“since 2.26 a library”).
- **Clarifications after 2.22**: the language names one standard tool (two before 2.25) and 35 journal codes, the rest is the data of a host (subsection 7a); a record or form field named as a catalog list function is a warning, not an error; the name of a function or an tool `новый_ид`/`new_id` is not compared with the catalog words; a tree with another `alula_version` is a loading error; the `result` of a party `agent` is a type from `## Types` or a built-in type; the prose calls a party signal a signal, not a word.
- **Includes and libraries**: in `## Includes` — only subheadings `### Name` with key lines and tables of values (prose outside a subheading, a list are a check error); the file is found (next to the machine file, then in the folder of `--lib` or of the project setting), its hash matches the `Hash` of the include (the normalization is in section 9), instance names do not repeat; `## Requires data`, `## Requires parties`, `## Requires ends` of the library: every name is in the machine, a datum has the same type, a party has the same kind and the named signals are among its signals, an end is among the ends (section 9); there are no tools (`## Tools`, their calls) and no `## Includes` in the library; all the parameters of the include are named, there are no extra ones, a value fits the type of the parameter, and a value outside the closed set of words named by the type is an error; the old include syntax (a line `functions: <name> version <N> hash <hex12>`, a record `Pause(…)`) is an error with a hint (“since 2.26 — a subheading `### Name` in `## Includes`”); a state of a library declared by a heading in the section `## States` of a machine is a “declared twice” error.

**Release for the interpreter**. `unreachable` and `require(none)` are a program defect: the process is stopped by the engine (not the table); the machine state is not rolled back; the call response is an end with `NoResult`; the journal of the defect is at the engine's discretion. This is not a machine error (3.3): a defect does not lead to ERROR. A call refusal on a wrong input is a separate case: the event `input_rejected` (section 1).

## 11. Tests

A test is events and an expectation: an event (`start` with input, `response`, `failure`, `signal` of a party or of the machine with data, a term) → the state, the structured journal (code and parameters, rule 31), a subset of data, the queue. The comparison is by these four; the runner is in the product; the same test is run on the methodology automaton. The form of a test record is in general not set here (the runner format is in the product); the format fixes three things. **The file name**: a test is called `<name>.alula.test.json`; the root of the test file carries the key `"kind": "test"` (there is no schema number after a slash: the schema is bound to `alula_version`). **Event data**: a signal (of a party or of the machine) with one data field carries the value of that field — text (for example, `continue` with the field `author` — the value `"ivan"`, not an object); with several fields — an object `{field: value}`; without fields — only the name. **Parameters**: a test may carry `params` — a “key → value” table with the keys `project.<key>` (section 1, “passing values from outside”); a parameter not named keeps its default value.

## 12. Catalog of built-in functions

The names of the catalog functions are quoted here in the English form (`has`, `require`, `require_non_empty`, `record_text`, `without_key`, `first_where`, `fold`, `new_id`, etc.); the Russian names are in the [word table](alula-keywords.tsv), the kind `catalog` (1a).

All catalog functions are of the class `pure`: they are called wherever an expression is allowed; the exception is the standard tool `new_id` (the last row). The list functions (`filter` … `fold`) are called as a method of their first argument — a list: `xs.filter{|x| expr}` (3.1); in a signature the first parameter `xs []T` is the method receiver (every parameter of a signature has a name); a call of a list function as an ordinary call is an error. A lambda parameter is written in a signature by the function type `name fn(T) -> R` (Russian `имя функция(T) -> R`, as D20 of Nova): this is a record of documentation — the language has no function type, a lambda stands only as an argument of a list function (3.1). A range is the operators `a..b` and `a..=b`, there is no function `range` in a file. The other tools are declared in the machine file (section 7), they are not in the catalog.

| Name | Signature | Class | Meaning |
|---|---|---|---|
| `has` | `(x ?T) -> bool` | pure | true if `x` is not `none` |
| `require` | `(x ?T) -> T` | pure | the value; with `none` — `unreachable` (3.3) |
| `require_non_empty` | `(x "" \| … ) -> the set of x without ""` | pure | a value different from `""`; on `""` — `unreachable`; the result set is the set of `x` without `""` (3.2) |
| `text` | `(x A) -> str` | pure | `A` is int, f64, str, a literal set, `id`, an enumeration, `State` or `?A`; the format is in 3.3 |
| `record_text` | `(e JournalEvent) -> str` | pure | `событие <код>` (the Russian word “event” and the code) if there are no parameters, otherwise `событие <код>: имя=значение, …` (through commas, in the order of writing) — the same display of the code without a template as in the [journal](https://github.com/unitcraft/ai-dev-methodology/blob/main/state-machines/state-machine-journal.md), section 3 |
| `float` | `(x int) -> f64` | pure | |
| `int` | `(x f64) -> int` | pure | the fractional part is dropped toward zero; out of range — a machine error |
| `length` | `(x []T \| map[K, V]) -> int>=0` | pure | only a list and a map; on a string — a type check error |
| `a..b` | `(a int, b int) -> []int` | pure | an operator: `[a, b)` — half-open, empty when `b <= a`; in the tree — a call `range` |
| `a..=b` | `(a int, b int) -> []int` | pure | an operator: from `a` to `b` inclusive — `a..(b + 1)`, empty when `b < a`; in the tree — a call `range(a, b + 1)` |
| `concat` | `(a str, b str, …) -> str` | pure | two or more arguments of the type `str` (an int and the rest — through `text(x)`); concatenation in order; a literal with insertions unfolds into it (3.1); `+` of text stays |
| `max`, `min` | `(a T, b T) -> T`, `T` is int or f64 | pure | |
| `keys`, `values` | `(m map[K, V]) -> []K`, `-> []V` | pure | the order is the order of writing the keys (section 2) |
| `without_key` | `(m map[K, V], k K) -> map[K, V]` | pure | no key — the same map |
| `remove` | `(xs []T, x T) -> []T` | pure | removes all elements equal to the second argument |
| `journal_event` | `(code literal, name: str, …) -> JournalEvent` | pure | an event value for `journal(value)`; `code` is a string literal, the pairs `name: value` are the event parameters (named arguments are allowed only here, in `journal` and in `machine_error`, 3.1) |
| `end` | `(s State) -> bool` | pure | true for states of the kind “end”; needed by libraries |
| `filter` | `(xs []T, f fn(T) -> bool) -> []T` | pure | a list function, the method `xs.filter{…}` |
| `map` | `(xs []T, f fn(T) -> U) -> []U` | pure | a list function |
| `any`, `all` | `(xs []T, f fn(T) -> bool) -> bool` | pure | list functions; on an empty list `false` and `true` |
| `count` | `(xs []T, f fn(T) -> bool) -> int>=0` | pure | a list function |
| `first_where` | `(xs []T, f fn(T) -> bool) -> ?T` | pure | a list function |
| `dict` | `(xs []T, k fn(T) -> K, v fn(T) -> V) -> map[K, V]` | pure | a list function: a map from a list; a repeated key is a machine error |
| `fold` | `(xs []T, init A, f fn(A, T) -> A) -> A` | pure | a list function; left to right |
| `time_to_text` | `(ms int) -> str` | pure | milliseconds since 1970-01-01 UTC into ISO 8601 text in UTC with the suffix `Z`: `"2026-10-25T14:20:00Z"`, with non-zero milliseconds `"2026-10-25T14:20:00.123Z"`; there are no time zones, so a step is reproducible; outside the range 0001-01-01…9999-12-31 — the machine error `overflow` |
| `text_to_time` | `(t str) -> ?int` | pure | the inverse: a text of the same form (seconds and the suffix `Z` are required; the fraction of a second is 1–3 digits) into milliseconds; empty for a text not of this form: without `Z` or with another zone, with the second 60, with a fraction longer than three digits, for the year 0000 |
| `sha256_text` | `(s str) -> str` | pure | SHA-256 of the exact UTF-8 bytes, 64 lowercase hexadecimal digits. No normalization or added newline. |
| `is_ascii_word` | `(s str, limit int) -> bool` | pure | A nonempty string of at most limit ASCII letters, digits, underscores or hyphens. Nonpositive limits return false. |
| `is_lower_hex` | `(s str, n int) -> bool` | pure | Exactly n ASCII digits from 0–9 and a–f. Zero matches only empty text. Negative widths return false. Odd widths are valid. |
| `hex_to_text` | `(hex str) -> ?str` | pure | UTF-8 from pairs of ASCII hexadecimal digits, case insensitive. Empty input gives a present empty string. Odd length, separators, invalid digits or invalid UTF-8 give none. |
| `json_items` | `(raw str) -> ?[]str` | pure | Read one JSON array. Return its elements as JSON texts in order, including duplicates. An empty array yields a present empty list. Invalid JSON, duplicate object keys at any depth or another root type give none. |
| `json_field` | `(raw str, key str) -> ?str` | pure | Read one JSON object. Look up one exact top-level key after unescaping. A missing key, invalid JSON, duplicate keys at any depth or another root type give none. JSON null gives the present text `null`. Both JSON functions serialize values again. Use decode for type checks and the original bytes for evidence. |
| `decode` | `(text str) -> DecodeOutcome(T)` | pure | reads the text by the type `T` with the external response codec of a party `agent` (section 1): a value read is the form `Accepted { value }`, a text that does not read is `Rejected { path, reason }` (`path` is the place in the text of the form `$.a[1]`, `reason` is what is wrong); the type parameter `T` is derived from the expected type of the call site (3.2): the site must expect `DecodeOutcome(X)`, and then `T` is `X`; a site without an expected type (`let x = decode(t)`) or with a type of another form is the check error “the type of the decoding is not derived” (section 10) |
| `new_id` | `() -> id` | volatile | **not a pure function**: a standard tool, non-deterministic; allowed only in `let` of the “On entry” of an operation, the value is fixed in the record of the step (section 7) |

Actions are section 5; their class: `journal`, `machine_error`, assignments are acting (a write into data and the journal in one commit with the step); `pass`, `cancel_open` are acting (after the commit); a call of an tool is by the class of the function.
