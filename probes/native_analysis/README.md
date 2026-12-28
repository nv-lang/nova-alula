# Black-box acceptance of `compare` and `verify`

`proof.py` (Python standard library only) runs the two commands as a user does and judges their
exit codes, JSON reports and silence about payloads. It imports nothing from `tools/`, reads no
source of the commands and uses no fake CLI: every step is one `alula inspect` on a real machine.

```sh
# the reference scripts, with the inspect CLI beside the repository
python3 -I probes/native_analysis/proof.py --cli target/alula
# a native executable with the same commands; it also inspects
python3 -I probes/native_analysis/proof.py --native /path/to/alula
# other command lines, given as argv prefixes
python3 -I probes/native_analysis/proof.py --compare "alula compare" --verify "alula verify" --cli /path/to/alula
python3 -I probes/native_analysis/proof.py --only compare_changed --only verify_closed
```

`--cli` (or `$ALULA_CLI`) is what both tools receive as their `--cli`; the default is `target/alula`. Exit 0 when every selected check passes, 1 when one fails,
2 when the setup cannot run. The whole suite takes about 45 seconds with the reference scripts.

The commands under test:

```
compare OLD NEW --history FILE [--cli PATH] [--registry PATH] [--values]
verify --cli PATH MACHINE --scenario FILE --json [--registry PATH] [--budget-steps N]
        [--budget-states N] [--budget-depth N] [--timeout S] [--repeat N] [--show-states]
```

## Machines

| Machine | Source | Used for |
| --- | --- | --- |
| `Retry` | `examples/retry.alula.md`, unmodified | the request lifecycle: send, answer, timeout, journal, finish |
| `Retry` idle 6000, other prompt, other journal code | derived from the text of `Retry` in the private directory | divergences at step 0 and step 3, a changed send |
| `Echo` | `examples/echo.alula.md`, unmodified | a cycle that grows the state with every turn |
| `Cycle` | written by the suite in the private directory, `alula check` passes | a closed two-state cycle, an escape, a dead branch |

`Cycle` is a `free_input` party without a counter, because `agent` and `human` parties must count
their requests and that count is part of the state. `Idle` and `Ping` form a cycle (`next`, `back`);
the exit `done` to `Closed` stands only in `Trap`, which `Idle` reaches by `trap`.

## What is checked

`compare` (9 checks):

- Identical versions: exit 0, every step `same`, effects, parties, pins of source, registry and journal.
- First divergence: exit 1, `first_divergence` at step 0 in `planned_orders`, later steps still `same`.
- Late divergence at the last step after three equal steps.
- Changed send: the new prompt diverges at step 0 and leaves the recorded answer `send_changed`,
  the later steps `not_reached`; exit 1, the new side has one effect.
- A late answer to a request the timeout already closed is `send_not_open` on both sides, exit 3
  with no divergence; an answer bound to the resend is refused (one request ID, two send steps).
- Truncated history: exit 3, `truncated`, `incomplete` counts the missing steps; a divergence wins.
- Refusals before any replay (exit 2, a message on stderr, no report): wrong source, registry or
  journal pin, swapped sources, a missing source, a registry override that breaks the pin, the
  wrong format or version, an empty event list, `recorded_steps` too small, unknown kinds, a
  request event without `response_to`, an `input` with one, a send index that is not earlier, another
  request in the event and its binding, an empty party, two request IDs on one send step, a missing
  or broken history, a missing `--history`, a missing source, an unusable `--cli`.
- Privacy: the reply and the prompt never appear in the default report; both are present as
  digests; `--values` prints them.

`verify` (7 checks):

- Cycle with escape: exit 0 `verified` on a closed graph with no cutoff; budgets, usage, the pins
  of machine, CLI, scenario, registry and journal, identical evidence of a second run; the same
  scenario under `--budget-depth 3` is `inconclusive`.
- Closed cycle: without `trap` and `done` no path to `Closed` exists: exit 1, an `unreachable`
  counterexample of length 0 at the initial state, the same one under `--repeat 2`.
- Progress on every branch: `Idle` escapes but `Ping`, entered without `back`, cannot: `unreachable`
  at `Ping` along `start, next`, while the accepting state is also reached.
- A real counter cycle: `Echo` counts every message, so the graph only closes at the depth bound
  and the verdict is `inconclusive` with `cutoff ["depth"]`; `start, close` alone is `verified`.
- Budgets: `depth`, `steps` and `states` of 1 each give exit 2 with their own reason; `--budget-depth 0`
  lifts the limit; the budgets are reported.
- Safety: a forbidden state is found along the shortest path `start, answer, reject` with identical
  evidence of two runs and digested trace entries; a rule that holds gives `verified`; a rule broken
  by the initial state has length 0; `order` and `row` rules.
- Refusals (exit 3, no report): no property, both `initial` and `start`, unknown field, empty or
  duplicate label, bad event, unknown `where`, malformed JSON, missing machine or scenario,
  missing `--cli`, unusable `--cli`, a non-positive budget, timeout or repeat.

Every command also runs in a directory that must be left as it was.

## Limits

- The reference scripts define the expected exit codes and report fields; the suite checks a
  native CLI against the same contract. A difference is a failure to look at, not automatically a
  defect of the native side.
- `inspect` accepts any `request` in an event, so the binding of a response to an observed send
  is checked only through the history. `send_ambiguous` and `request_consumed` are not produced
  by these machines and are not covered.
- No machine with two request kinds in one state is exercised; the `cancel` order does not appear
  in an `inspect` report of `Retry` (the rerun cancels implicitly), so it is not checked.
- Cycles in machines with `agent` or `human` parties always grow the state; they can only end at a
  budget cut-off, which is shown with `Echo` and is a limit of the model, not of the suite.
- The privacy checks use one high-entropy reply and the prompt. Digests are unsalted; a low-entropy
  payload can be guessed from its digest, as the tools say.
- `verify` is run with `--json` only; the text report and `--timeout` are not checked.
- The suite does not build anything and sends nothing; it needs a working `inspect` for `.alula.md`
  sources with `examples/registry.md` and `examples/journal.md`.
