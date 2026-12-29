# Compare two pinned machine versions on a recorded history

Use the built-in command from the repository root. This fixture should exit
with code 1 and show a different first send. No receiver is invoked.

```sh
alula compare examples/retry.alula.md probes/compare/retry-idle-6000.alula.md --history probes/compare/history.json
```

The following Python reference is retained for differential tests.
Task 183, `compare --history`. `tools/alula_compare.py` (Python standard library only)
replays one event history on two pinned versions of a machine with the existing
`alula inspect --json`, and prints the first divergence, the ordered effects, the parties and
the results of each version. It sends nothing and changes no snapshot, journal or history.

```sh
export ALULA_CLI=/absolute/path/to/alula
python3 -I tools/alula_compare.py examples/retry.alula.md probes/compare/retry-idle-6000.alula.md \
    --history probes/compare/history.json --cli "$ALULA_CLI"      # exit 1, divergence at step 0
python3 -I tools/test_alula_compare.py                                # ALULA_CLI=... chooses the CLI
```

The fixture is `examples/retry.alula.md` against a copy whose idle term is 6000: the send differs at
step 0 (`planned_orders`), the answer, the note and the acceptance are the same.

## Command

```
python3 -I tools/alula_compare.py OLD NEW --history FILE [--cli PATH] [--registry PATH] [--values]
```

`OLD` and `NEW` are the machine sources (`.alula.md` or a compiled tree); their SHA-256 must equal
the pins in the history. `--cli` is the `alula` executable (default: `alula` on `PATH`). `--registry`
replaces the host registry of both versions and cannot bypass a pinned registry: its digest must
match the pin. `--values` prints payload values; by default they are digested.

## History format

One JSON object, `"format": "alula-compare-history"`, `"version": 1`. Paths are relative to the
history file.

| Field | Meaning |
| --- | --- |
| `initial` | The snapshot both replays start from (a machine state object or an engine snapshot). |
| `versions.old`, `versions.new` | `sha256` of the source (required); `source` is an optional label. Optional `registry` and `journal` objects `{path, sha256}` are checked the same way and passed to `inspect`. |
| `events` | Ordered steps. Each has an `event` object as `inspect` takes it (`kind` among `input`, `progress`, `answered`, `refused`, `expired`, a `name`, and for a request event its `request`), and an optional `id` for the report. |
| `response_to` | Required on every request event, forbidden on `input`: the observed send `{request, send, party, input}`, where `send` is the index of the earlier step that sent it. |
| `recorded_steps` | Optional length of the real run. A shorter `events` list is a truncated history. |

Each step starts from the `after` state of the previous one, so the history is one run, not a set
of independent samples.

## What is refused (exit 2, no report, nothing is run)

- A source, registry or journal whose digest differs from its pin; a file that cannot be read.
- A history of another format or version, a step with an unknown kind, a request event without
  `response_to`, an `input` event with one, a `send` index that is not an earlier step.
- An event whose `request` differs from the `request` of its observed send, or two different request
  IDs bound to the same send step. One planned send has exactly one request.
- `recorded_steps` smaller than the number of events.

Refusal messages name the step index and the field, never a request ID or a payload.

## Incomplete evidence (exit 3 with no divergence)

A response is fed to a version only when that version's own replay has planned, at the `send` step,
exactly one open send to the observed party with the observed input. Otherwise the event is not fed
and the replay of that version stops: the step and the ones after it are `incomplete`, with the
reason on each side.

| Reason | The replay shows |
| --- | --- |
| `send_not_open` | no such send, or it was cancelled or already answered (`answered`, `refused`, `expired` close it; `progress` does not) |
| `send_ambiguous` | two sends in that step |
| `send_changed` | a send to another party or with another input |
| `request_consumed` | a second terminal response to a request already closed |
| `inspect_exit_N`, `inspect_output_not_json`, `inspect_report_incomplete` | `inspect` did not produce a report |
| `not_reached` | an earlier step of this version was incomplete |

A divergence and an incomplete step can coexist (a changed send is a divergence at its step and
leaves the recorded answer without evidence at the next one); the exit code is then 1.

## Report and exit codes

One JSON object on stdout: `versions` (the checked digests), `machine`, `steps` (each `same`,
`divergent` with its `fields`, or `incomplete` with the reason per side), `effects` (the planned
orders of every compared step per version, in order), `parties` (the parties sent to), and `summary`
with `first_divergence` (step, fields, old and new values). A step is compared field by field in the
order `transition`, `matched_rows`, `planned_orders`, `after`.

| Exit | Meaning |
| --- | --- |
| 0 | Every step is the same and the history is complete. |
| 1 | At least one divergence. |
| 2 | Refused before any replay. |
| 3 | No divergence, but some step is incomplete or the history is truncated. |

Secrets: the report keeps kinds, parties, codes, row IDs and state names in clear and digests every
value under `input`, `params`, `text`, `data`, `content`, `value` and `prompt` (unsalted SHA-256,
16 hex digits). The digests prove that two values differ but do not reveal them; a low-entropy
payload can still be guessed from its digest, so do not treat the report as safe for such values.
`--values` prints them. The snapshot and event files written for `inspect` live in a private
temporary directory that is removed at exit.

## Limits

- The unit of comparison is the machine step as `inspect` evaluates it. Engine admission, delivery,
  version pinning, persistence and the real request IDs are outside: `inspect` accepts any `request`
  in an event, so the binding above is the only thing that keeps an old response from a changed
  request, and it rests on the history recording the observed send truthfully.
- The request ID of a send is not produced by `inspect`; the history supplies it. Two sends of one
  step cannot be told apart and make the step `send_ambiguous`.
- Permissions are not part of the `inspect` report; the effects show parties, journal codes, signals
  and results, not the authorities they need.
- After a divergence the replay continues on each version with its own evidence, so later steps
  compare states that already differ.
- The tool writes nothing outside the temporary directory; `inspect` itself may read
  libraries beside the machine.

## Required authority: `alula authority` and `tools/alula_authority.py`

The built-in command and the Python tool build the same report. The command is the replay of
`alula compare` in memory (no `inspect` process, no `--cli`):

```sh
alula authority probes/compare/authority/deploy-v1.alula.md probes/compare/authority/deploy-v2.alula.md \
    --history probes/compare/authority/history.json            # a short text, exit 1
alula authority OLD NEW --history FILE [--registry FILE] --json # the JSON report below
```

`ALULA_NATIVE_AUTHORITY=1 python3 -I tools/test_alula_authority.py -k test_real_` runs the real checks
of the Python tool against the command (`ALULA_CLI` names the executable); the checks of the command over
the memory file system are `src/alula_cli/authority_test.nv`. Differences from the Python tool:

- The parties come from the tree the machine was loaded from (the same for a JSON source and for a file of
  Alula, in either language): `party_kind` is the word of the kind (`agent`, `human`, `service`, ...).
  `source_notes` is kept: empty for files of Alula, and for a JSON source the note that only the tools its
  tree calls are known.
- The registry is the one the machine was really loaded with: a `registry.md` beside the source that the
  history does not pin is read too (the Python tool looked at the pinned or overridden file only).
  `reads` and `writes` are joined with `; `; `registry_missing` of a tool is true when the registry holds
  services or tools and not that tool.
- The tools of a file of Alula are read from its `## Tools` (or `## Инструменты`) fence: the tree keeps only
  the tools a row calls, and a declared tool that no row calls is still a requirement.
- Without `--json` the command prints a short text with the same exit code.
- A removal is proven (`incomplete.removals_proven`) only when both replays are complete, the history is not
  truncated, the registry of each side is pinned by the history, and no side is a JSON source: an unpinned
  registry (an override, or a `registry.md` beside the source) may change, and a JSON source shows only the
  tools its tree calls, so a tool it does not call cannot be told from a removed one. `incomplete.unproven`
  lists the sides and the reason (`registry_unpinned`, `tool_inventory_unknown`); such a report has the
  evidence `incomplete` and the code 3 when nothing differs, never 0.


Task 183, the "needed authorities" of `compare --history`. The same history, the same replay as
`tools/alula_compare.py` (`alula inspect --json`, offline), one more result: what the host must be
allowed to do for each version, and the difference.

```sh
export ALULA_CLI=/absolute/path/to/alula
python3 -I tools/alula_authority.py OLD NEW --history FILE [--cli "$ALULA_CLI"] [--registry PATH]
python3 -I tools/test_alula_authority.py            # ALULA_CLI=... chooses the CLI
```

The pins are checked exactly as in the comparison (`--registry` replaces the registry of both
versions and cannot bypass a pin). The fixture of the service and the tool:

```sh
python3 -I tools/alula_authority.py probes/compare/authority/deploy-v1.alula.md \
    probes/compare/authority/deploy-v2.alula.md --history probes/compare/authority/history.json \
    --cli "$ALULA_CLI"     # exit 1: the service archive_branch is added, the tool close_agent_turn is declared
```

### Requirements

| Kind | From | Fields |
| --- | --- | --- |
| `party` | every party of the source; a planned `send` or `cancel` | `id`, `party_kind`, the `service` record it resolves to, the `idle_terms` met |
| `service` | a party of the kind `service` and its record in the registry | `input` and `result` types; `registry_missing` when the record is absent |
| `tool` | the `## Tools` declarations of the source and the tool metadata of the registry | `class`, the hidden `reads` and `writes` |
| `journal` | a planned `journal` order | the code |
| `timer` | a `send` with an idle term above zero | the party and the term; a term of 0 is no timer |
| `finish` | a planned `finish` order | `response` or `refusal` |

`steps` lists the steps of the history that exercised the requirement; `[]` means the version
declares it and this history never reached it. The report holds names, kinds, types and codes only:
no request body, datum or answer.

### Changes

`changes` has two scopes. `exercised` holds the requirements the history reached on at least one
side; `declared` holds the ones no step reached (a party or a tool that this history never used).
Each scope has `added`, `removed` and `changed` (the field, the old and the new value).
`registry` compares the two registries as tables of services and of tool metadata.

| Exit | Meaning |
| --- | --- |
| 0 | The authority is the same and the evidence is complete. |
| 1 | At least one requirement was added, removed or changed. |
| 2 | Refused before any replay (the same refusals as the comparison). |
| 3 | No change in the replayed part, but some step is incomplete or the history is truncated. |

### Limits

- A tool call is not an order of `inspect`: the scripted host has no answer for an unscripted tool
  and the step ends with `machine_defect`. The report names such a tool in `offline_unavailable`
  and keeps its requirement with the step; the replay of that side stops there. A tool whose row
  the history does not take is `declared` with `steps: []`, and the tool cannot say whether the real
  run called it.
- When a side is incomplete, `incomplete.removals_proven` is `false`: a requirement missing on that
  side may only be unreached (the old `finish` of the fixture while its replay stopped at step 2).
- The authority is derived from the declarations and the orders. The real authority of a host (its
  binding bundle, its policy) is outside the history; the report says what the host must hold, not
  what it holds.
- A source in the JSON tree form is not parsed: its requirements come from the orders alone, and
  `source_notes` says so. A Russian and an English source build the same `party_kind` (the words of
  the kind are brought to the English ones).
