# Alula 0.36. Language and standard executor integration plan

[Русский](alula-036.ru.md) · Baseline v0.35.3, 4a8960f. Working design. Commands and new APIs are provisional.

**Acceptance** requires one clean installation of `alula` running the Carina Pilot, Oracle and the queue fixture workflows below. Users supply machines, libraries, a registry, input and access configuration. External programs such as bb, git and the Oracle compiler are installed prerequisites. No application-specific Nova, Bash or Python orchestration remains, including startup, monitoring, recovery and cleanup. Changing a table rule must change the outcome without rebuilding the executor. Moving the workflow into a command line or a `release_all` handler fails acceptance.

## 1. Integration

This plan combines input visibility revision 2 and executor proposal 34a1389. Section 2 resolves the source version question. Release follows joint acceptance and owner approval.

| Stage | Owner | Evidence |
|---|---|---|
| A–B | Implementation branch `alula-0.36-design` | Source version routing, 0.36 package fixtures, migrator, sole package version and Admission pin update |
| C–D | Implementation branch | Scope checks, library isolation, report, tests, bilingual specification and changelog |
| E1 | Implementation branch | Installation, start, durable step, recovery, real timer and HTTP polling |
| E2 | Implementation branch | Scoped files, processes, locking, reconciliation and end-to-end Pilot |
| E3 | Implementation branch | Oracle and the queue fixture, compatibility of other consumers and end-to-end results |
| Review and acceptance | Lead | Independent code review at each stage, consumer retests and final verdict on the integrated SHA |

A–B have local implementation work. Version guards, C–D and E1–E3 need separate evidence. E1 can exercise calls available in 0.35. Integrate and verify on one SHA. New application machines target 0.36. Keep the [probe](../probes/standard-executor/README.md) at 0.35 for compatibility. Test constructors, IndexMap and StringBuilder separately, including external imports and byte equality of canonical JSON, hashes and tool signatures.

## 2. Language and versions

- Route by parsed source version through `TxFull.source_version`, `check_machine_as` and `load_machine_as` before promoting the tree. Use `alula_version` alone for new rules. Preserve legacy headers, `format` and unversioned tree handling. Validate direct JSON under its own version. Skipping validation must not enable execution of a forbidden row through header promotion.
- Valid legacy Markdown may emit a current tree with unchanged `revision`. Reject illegal 0.35 row reads before promotion. Exercise 2.25, 0.32–0.35 and 0.36 with one CLI, rendering, `Decode`, `service`, library and artifact versions. Validate each included module under its own rules or reject unsupported combinations explicitly.
- In 0.35 allow input in input invariants, initial values, `non_decreasing` upper bounds, Request, Set, profile and silence deadline. Once validated input is bound to the instance, 0.36 also allows row conditions and actions, entry, acceptance, common events, end conditions and replies. Restoration preserves the same input.
- `input.limit` denotes the original, while `limit` may track the remaining amount. Require the prefix. Allow copies without warnings. Preserve them in migration for engine, library, journal and `all_data` dependencies. Optional lint is separate.
- Reject pre-call reads in constants, parameters and request limits for both 0.35 and 0.36 by evaluation site. One host had zero such reads in 2357 machines and 979 trees. Recheck consumer packages.
- Pure functions take input only as arguments such as `f(input.x)`. Check nested calls. Libraries use `Requires data`. Validate initial values, states and common events after `brings` expansion and preserve these rules across tree loading.
- Derive `input_reads` outside the tree without values or changes to `reads` and `all_data`. Proposed order is unique ascending JSON names per scope with a whole-record marker. Cover function arguments, states, calls, entry, acceptance, global profiles and events, ends including error ends. Reject injected tree keys.
- Test both languages, Markdown → JSON → load and direct JSON, each legal and illegal site, unknown fields, missing input, two distinct instances, a nested call, pause and recovery. The 0.35 → 0.36 migrator updates headers and include hashes, rebuilds matching pairs and stops before writing on conflict. Test dry run, a clean second pass and preserved copies.

## 3. One call mechanism

Proposed installed executor smoke test

```text
alula start poll.alula.md --registry registry.md --config executor.toml --input input.json
alula resume <instance-id>
```

`start` verifies the package, bindings and grants before effects, persists identity and returns an instance ID. `resume` opens the pinned package. `alula run` remains the tester. Recheck grants before dispatch. Missing bindings or grants fail closed. Never fall back from a local service to the network implicitly.

The machine decides transitions, retries, concurrency and failure handling. The registry declares types and tool class, Nova binds implementations, environment configuration grants rights. Pure tools use only arguments. Replay uses recorded volatile reads. Long operations use ordinary service parties, requests, replies and failures.

The [poll machine](../probes/standard-executor/poll.alula.md) passes its input interval to `timer`. The fixture uses `interval_ms: 30000`. No dedicated deadline syntax is needed. A wake allows another CI read for the same SHA. Only CI can confirm success. Test a different interval without changing the machine.

| Capability | Minimum guarantee |
|---|---|
| Timer | Positive milliseconds. Persist absolute UTC deadline, wait address and generation upon admission. Retain the deadline across restart. Reject stale replies after cancellation and reopening. |
| HTTP | Named routes, allowed destinations and methods, checked redirects, timeout and body limits. Keep secrets in the executor. Separate HTTP status from lost replies. |
| Process | Approved program and validated argv without a shell, cwd, stdin, timeout, separate stdout and stderr caps, exit code and truncation flags. Truncated output cannot prove marker absence. |
| Files | Independent rights scoped to a root, bounded offset reads, hashes, exclusive create and atomic replacement. Refuse on path substitution or loss of confinement. |
| Storage | Conditional revision writes, ownership and locks, receipt lookup and outstanding action recovery. |

The [13 declarations](../src/thin_host/registry.md) are mapped to the six standard parties in [the matrix of transition](executor-providers.md): where every name goes, with which contract (3.1), and what is left to check. The real checks of the providers are not made.

### 3.1. The contracts of the standard parties

Approved by the owner on 26 December 2026 by edition 2 of the plan of transition (six families of services; the set is open, additional application services are allowed; a machine sees only the parties declared to it; one service may have several named bindings with different rights). The form is the existing one: a party of the kind `service`, a record of the input with the one field of the variant of the call (its own payload for every operation), a variant of the result; shown on a compilable stand, [probes/parties036](../probes/parties036/README.md) (in English; the Russian problem is kept there), for Process — the others take the same form. The key of a call is one everywhere: **the identifier of the instance and the identifier of the intention**; it survives a restart, and a new call has a new key even with the same content. The link of the key to the fingerprint of the request is kept until the handover.

| Party | Operations: request → result | Rights | Repeatability | Fingerprint and the (irreversible) moment of the handover | Confirmation | Reconciliation of the unknown |
|---|---|---|---|---|---|---|
| Process | run to the end → the outcome; start → a stable identifier; state; wait for → the outcome; stop | the profile: programs, working folder, environment, descriptors, resources | an effect; never repeated blindly | the program, argv, cwd, environment, the hash of stdin; argv handed to `exec` | a receipt with the identifier of the launch and the outcome (code, signal, timeout), written before the answer | by the identifier of the launch in the registry of the launcher; no record, an empty search, a PID by itself prove nothing: `Unknown` until an outside confirmation |
| HTTP | a request (method, named route, parameters, allowed headers, body) → status, allowed headers, bytes | the binding: origins, methods, routes, limits, TLS; the secrets stay with the executor and are never sent to an address that is not allowed | by the contract of the route: the name of the method is not enough; a read is repeatable before the record only with the explicit guarantee of the route, the rest is an effect | the method, route, parameters, the hash of the body; the first bytes into the socket | any status that came (404 and 503 included) is an answer; a lost reply is `Unknown` | by the contract of the route (a status by the key, for example); there is no universal `/status`; **a failure of the lookup itself is not a refusal of the request**: only a 2xx with a body closes the unknown |
| Files | read (with an offset, the identity of the file and the bytes), exists, list; write, move, delete | separate rights to read and to change inside the named root | the reads are volatile: the result is recorded before it is used and replayed from the journal; the changes are effects | the path and the hash of the content; the atomic `rename` inside the root | a receipt with the new identity of the file (the hash) that tells one's own action from a state that merely coincides | by comparing the hash or the absence with the fingerprint; a substituted path, a link, a lost boundary — a refusal |
| Timer | wait (a positive interval) → the moment has come | a positive interval, a bound of the wait | not an effect, but a wait with an identity: the absolute term and the generation; one arming — one generation | the UTC term and the generation; the start of the alarm after the term is written | the `due` line of the journal of the admission, written and synced before the wait | by the absolute term and the generation: an event of another generation is not the answer, before the term and after it |
| Reservation | take (the key of a resource, the owner) → taken / taken by another; check the ownership; release by a proof of the ownership | the named resources; the lock of the instance is a device of the executor, not this party | an effect | the key of the resource, the owner, the term; the record of the owner in the store of the resource | a receipt with the token of the owner and the term | by reading the owner of the key: one's own token — applied; another's or none while the term lasts proves nothing; busyness is told from a failure; a stale owner does not release a new reservation |
| Agent | a call (instruction, input) → a checked answer | the configured agent and the budget | a paid effect: never repeated blindly | the instruction, the input, the model; the prompt handed to the provider | a receipt with the identifier of the provider's answer and the fact of the issue | by the identifier of the call at the provider, when the provider gives one; else `Unknown`; a heartbeat does not prove the absence of the effect |

**Process lifetime.** The operator sets `lifetime` in grant.json for the exact command. It is absent from the machine request. Use `foreground` only with RunIt without a queue for trusted invocations known not to leave background work. Services and invocations with uncertain behavior require `managed`, a queue and StartIt. Direct calls cannot substitute for managed launch. Missing, unknown and mismatched lifetimes prevent launch. Reissue older grants and recompute their hashes. On Windows, the managed profile requires a separately started dispatcher and an observer for each admitted job.

The common rules of execution (by the plan, section 4): an installation pins the versions of the machine, the registry, the executor and the bindings, a resume checks the pin and checks the acting rights anew; for an effect — a stable key, a fingerprint, a conditional admission before the handover, a repeat with another body is a conflict, an unknown outcome is reconciled by the same key, an automatic repeated handover is forbidden; the revocation of a right is serialized with the last permission to hand over through one owner of the right (the revocation first — zero handovers; the handover first — an operation that has begun); the journal of the events of the machine and the journal of the admission of the effects are different, an instance has one authoritative writer of the admission; the results with bytes are kept without loss, the text is checked for UTF-8, the secrets never enter the tree, the journals, the diagnostics and the answers of the machine. `sha256`, the stable sort and the extraction of JSONL records are not parties: they are the common deterministic library of pure functions.

What the stand showed about the language itself (without a change of the compiler; see the README of the stand): a record of the input with a field of the variant is expressible and gives one tree with two operations; **the Russian problem** (fixed) — with a Cyrillic name of the type of the variant the field of the record that refers to it was not renamed in the tree: the reader of the host registry (`src/machine/host.nv`) renamed the rows of `## Names` of the types, the forms and the fields, but not the type that a field of a record or of a form names; the machine takes the names of the contract of the service from the registry and could not find the type (for Latin the written name IS the JSON name, so an English registry never showed it); the fix is one place, without a change of the format and without bypassing a guard, the test is `src/machine/registry_v2_test.nv`; a type may not be named in Latin in a Russian file (the guard of the source language); the Russian stand `probes/parties036/russian-type-name/` passes the same 8 tests, compile -> render -> compile, its external names are those of the English one; the input of a service is a record only; the id of a party is lower case Latin without a dot; a row of an answer of an appeal has no condition — the branch by the payload is a fork; the check of the fields of the request against the types of the record of the input (fixed): a statically provable mismatch — a literal of another family, a datum or a field of the input of another type, a variant or a record of another declared type, in the payload of a variant too — is refused with the place of the field, in the check of the text and in a direct load of a tree (`check_request_types`, `src/machine_table/check.nv`); a type the machine does not declare and an expression of a type the check does not derive are not a proof; the payload of a variant or of a record has exactly the fields of its declaration (the rules of the engine: an extra and a missing field are errors, each named apart); an id and a set of texts are texts on the wire; `int` and `int>=n` fit each other (AL-47); arithmetic on a string is outside this check; an answer of the typed service with a wrong payload or with a refusal of its parse (fixed by the canon, section 1 "Сбой разбора"): the request closes exactly once as a failure `FormNotFixed` (the journal: `request_closed refused`, no `answered` before it), "On accept" does not run, nothing is sent again, the row `failure` of the state takes it, a code outside the list of the state comes as `NoResult` (4.3); an answer of another variant closes the appeal and gives the machine neither an answer nor a failure — an open boundary: the canon says an accepted answer waits for the transition by its event (rules 14, 16), so "to keep the request open and to take the right answer after it" is an interpretation to decide before a change of the semantics.

## 4. Failure and replay

1. Complete all transitions and derive final `send/cancel/signal` changes. Drop intents withdrawn before admission and retain independent signals. Errors and lost conditional writes produce no external dispatch.
2. Commit snapshot, revision, journal, outbox and receipts atomically. Bind the key to instance, request, generation and exact payload. Changed payload under the same key is a conflict.
3. Only the admission winner may send. Stopping an already dispatched operation needs a separate action. A transport receipt cannot establish completion.
4. After interruption between admission and result recording preserve an unknown outcome. Reconcile by key. Empty lookup and timeout never authorize retry. Await evidence. Replay reads no clock and repeats no effect.

E1 must kill the process on both sides of commit and admission, lose a reply, race two executors, revoke rights and exercise overdue, duplicate and late wakes. Compare direct execution and recovery by snapshot, journal and external call counts. Six scripted cases cover only table behavior.

## 5. Application acceptance

| Application | Workflow and negative control |
|---|---|
| Carina Pilot | Series lock, RunID, bb status, Git and approval checks, exclusive successor reservation by predecessor, fixed-target spawn, review and cleanup. Lose the spawn reply and verify one launch. Consume JSONL through LF, commit cursor with hourly and daily totals. Test rotation, duplicates and partial lines. |
| Oracle | Exact source and std, real builds and tests, archive hashes, candidate notes without placeholders before tagging, draft with assets and mirror checks. Preserve unrelated tags and reconcile a lost draft response. Publication requires a separate owner decision bound to checked hashes. |
| Queue fixture | Compare QueueKey → BatchPlan against the previous host on identical input, including equal (rank, sub, stamp), rotation, slots and quotas. Exercise up to 1024 items, disconnection, a busy queue, unrelated branch and test GitLab. Reconcile by SHA without a second slot, branch or MR. |

Record SHA, inputs, expectations and observed calls per workflow. Progress from simulators to isolated authorized real operations. Mutate a rule. Map each application function to a machine and its operations. Count physical Alula, Nova, Bash and Python lines, operation count and fraction of migrated workflows before and after. Separate build and test code.

## 5.1. Required 0.36 language and example changes

The implementation branch owns both changes before joint acceptance. The lead reviews and verifies independently.

1. Append one element with the action `ответившие.добавить(сторона)` or `answered.push(party)`. The compiler lowers both spellings and legacy `xs += [x]` to one append operation even without migration. Require a writable list and a matching element type. Evaluate address and value once in the original order. Appending a list as one item preserves nesting. Preserve concatenation `xs += ys`, empty and multiple items, numeric and string operations, and write permissions.
2. The 0.36 renderer, migrator and official examples use the new spelling. Test both languages, direct JSON, round trips and repeated migration. Leave comments and string contents alone. Verify order, old aliases, recovery, failure without partial writes and size boundaries. Compare time and copying across growing series within one step. Avoid copying the entire accumulator on every append. Measure inter-step snapshot persistence separately.
3. Rewrite all official examples and libraries in their source language including types, fields, parameters, data, states and locals. Demonstrate both spellings across `fan` and `batch`. Preserve external keys via Names and explicit bindings. Map Russian journal arguments to existing keys. Retain event IDs, service IDs and protocol strings. Compare JSON names, request arguments, outputs, journal events and library consumers. Refresh inclusion hashes.
4. Apply the language guard only to official fixtures. Mutations must catch mixed application names while allowing external IDs. Do not prohibit mixed names in user files.

Use `a += b` to extend a list and `c = a + b` to create a new list. `a.push(b)` always adds one element, including a nested list. No separate extension method is introduced. Use Nova `concat` for new lists and `push` or `append` for accumulation while preserving older values. Check `MAX_ITEMS` before allocating the result. Test empty operands, self-extension and nesting. Include manual copy loops in the standard library audit.

## 5.2. Ordered dictionaries and lookup audit in 0.36

The implementation branch moves `Value.Dict`, construction, lookup, updates and duplicate detection to `IndexMap`. Check recursive types and cloning in Nova. For every supported key, equality must match `value_compare(a, b) == 0` and equal keys must have equal hashes. A collision alone does not establish equality. Cover strings, numbers, enums, tuples and composite records. Preserve order-independent dictionary comparison and insertion-order iteration.

- `dict` evaluates key and value once in the existing order and returns `DuplicateKey` on repetition. `make_dict` keeps the first position and last value. Test value evaluation failure on a repeated key, absent keys and present empty values.
- Compare JSON, snapshots, journals, recovery, rollback and old value independence against the baseline. Measure construction, lookup and updates with growing counts of identical fixed-width workloads. Check for full traversal or copying on each insert.
- Inventory manual searches and candidates for `Map`, `IndexMap` and `Set` separately. Record duplicate rules, ordering requirements and cost. Preserve name shadowing and row priority. Justify replacements beyond dictionaries individually.

Before implementation compare `IndexMap[DictKey, Value]` with `IndexMap[Value, Value]`. Prefer a dedicated key type if it preserves pre-validation `$dict` decoding, tuples, snapshots and diagnostics. Measure conversion cost. Use `IndexMap[str, Value]` for internal string-only tables requiring insertion order. Do not stringify arbitrary keys. Verify that integer `1` and string `"1"` remain distinct.

For record fields compare the `[]RecordField` baseline, `IndexMap[str, Value]` and a canonically sorted array with binary search. At 3, 10, 30 and 100 fields measure construction, reads, single and multiple updates including copying and normalization, memory and serialization. Justify the choice with measurements. Eliminate repeated quadratic reconstruction on update. Check all construction paths, tuple positions 0 through 10, variants, duplicate names, `UnknownField` paths, comparison, JSON, snapshots and original value preservation. For Oracle workaround 45, test direct assignment and explicit cloning on 0.1.19, including copy independence. Remove only when verified.

## 5.3. Package-wide collection copying

Review unchanged element transfers in `for` and indexed `while` loops across implementation, tests and probes. Check `clone` for independent copies, `append` for extending buffers, `concat` for joining lists and standard collection for iterators. Replace equivalent loops across all modules. Check type bounds, copy depth, ownership, aliases, ordering and failures. Verify independence of lists returned by the engine. Record before and after counts, reasons for retained loops and retirement criteria for compiler workarounds.

Run a guard for simple manual copies with self-tests in the regular suite. Detect single-line and multiline transfers into new and existing buffers. Include controls for filtering, transformation, early exits, comments, strings and justified exceptions. Run normal and `--strict-effects` tests.

## 6. Decisions driven by probes

The queue fixture requires stable ordering without project-specific `stable_order` in the host. Compare a generic tool with `sort_by`. Test list accumulation without repeated copying, preservation of earlier values and `out_of_budget` diagnostics with a path at unchanged limits. Test word and line handling for Pilot.

Evaluate whole typed record forwarding, direct pure decision calls and a signal codec with `Applied`, `Ignored`, `Invalid(code,path,expected)` without values. Check nested records, failing element index, zero writes on error, response guards and row ordering on false. Each proposal needs a reproducer and API decision. Section 5 establishes the required outcomes while syntax remains open.

## 7. Before tagging

- Compare regular and `--strict-effects` tests with 29/2/1 passed/failed/skipped. Known issues include Windows commands and Os effects in battle_host and Linux symlinks in thin_host. Require no new failures. Failures on claimed executor paths block acceptance.
- Repeat guards, examples, CLI, migration, service bridge and storage tests. Rebuild consumer packages and check Cluster SDK, Methodology and Canopus. Preserve pin validation across `artifact_id` changes. Keep the old executor for active instances or validate explicit migration.
- Pin native Admission 0.36 to its own SHA. Retain cross-runtime checks on supported 0.35 fixtures. Record expected Alula.js rejection of 0.36 in acceptance and changelog. The owner permits release with this limitation.
- Record joint SHA, platforms, evidence per stage and outstanding issues. Tag publication requires separate owner approval.
