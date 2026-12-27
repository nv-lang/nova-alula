# The matrix of transition: the 13 names of the registry → the six standard parties

[Design](alula-036.md) · [Русский](executor-providers.ru.md)

Approved by the owner on 26 December 2026 (edition 2 of the plan of transition). The contracts of the parties are in [the design, 3.1](alula-036.md#31-the-contracts-of-the-standard-parties). The form of a party is shown by the stand [probes/parties036](../probes/parties036/README.md).

## Where every name goes

| # | The name in the [registry of 0.35](../src/thin_host/registry.md) | Its class before | Where | The operation | The state |
|---|---|---|---|---|---|
| 1 | `read_file` | a volatile read | Files | read (with an offset, the identity of the file and the bytes) | the contract is described; the provider is not moved |
| 2 | `write_file` | an action | Files | write | the same |
| 3 | `move_file` | an action | Files | move (an atomic replacement) | the same |
| 4 | `delete_file` | an action | Files | delete | the same |
| 5 | `file_exists` | a volatile read | Files | exists | the same |
| 6 | `list_dir` | a volatile read | Files | list | the same |
| 7 | `start_process` | an action | Process | start → a stable identifier | the same |
| 8 | `stop_process` | an action | Process | stop (a process of another — a refusal) | the same |
| 9 | `process_running` | a volatile read | Process | state | the same |
| 10 | `run_command` | an action | Process | run to the end → the outcome (code, output, errors, the cause: not started / signal / timeout) | the form of the operation is shown by the stand (two operations of one party); the provider is not moved; the legacy trusted shell adapter uses `cmd /c` on Windows and `/bin/sh -c` on Linux. It returns only the exit code and does not implement the argv contract |
| 11 | `acquire_lock` | an action | Reservation | take / check the ownership / release (the application reservation of a shared resource between instances; the lock of the instance is a device of the executor) | the contract is described; the provider is not moved |
| 12 | `parse_agent` | a volatile (paid) read | Agent | a call → a checked answer; a lost answer forbids a blind repeat | the contract is described; now an imitation in `src/battle_host/battle.nv` |
| 13 | `sha256` | pure | not a party | the common deterministic library of pure functions (with `sort_by` and the extraction of JSONL records) | it is computed for real (`std.crypto`); not carried into the library |

The network part of the probe of CI (`probes/executor_probe`: `ci` over HTTP, `timer`) goes to the parties HTTP and Timer; the special branches of `ci`, the revision, the statuses of the build and the field `pending` are removed from the standard executor after the comparison with the control machine of 0.35 (step 2 of the plan).

## What is left to check before the executor is admitted

1. `run_command` → Process: argv without a shell, cwd, environment, stdin, the terms of the queue, of the work and of the stop, separate caps of stdout and stderr with the reading kept up after the cap, the code of the exit, the refusal of the launch, a signal, the timeout and `Unknown` told apart; a stable identifier of the launch and the registry of the launcher for the reconciliation.
2. `start/stop_process`, `process_running` on a real pid: the stop before and after the record of the result, a repeat after a kill gives no second process, the stop of a process of another is a refusal.
3. `parse_agent` → Agent: a lost answer gives `Unknown`; a repeat does not call the service a second time.
4. The revocation of a right between the admission and the effect — a managed revocation serialized with the last handover (step 1 of the plan).
5. Files: a substituted path, links, limits, rotation; Reservation: two instances for one key of a series, a stale owner does not release a new reservation.

The items 1–5 are not made: the matrix says where a name goes and by which contract, but it does not replace the checks. The real behaviour of the outside services is checked on a dedicated test environment only; an imitation is not counted.

## Find migration sites

Compile the source with its real registry before running the inventory.
Supply a reviewed JSON map from the host's confirmed binding names to the
legacy names in the table. For example, {"shell_cmd":"run_command"} maps
only the confirmed shell binding. A coincidentally named local
definition is left alone. Run:

    python3 tools/audit-legacy-tools.py --bindings bindings.json machine.alula.json

Each result names the compiled file, its JSON Pointer, the call context
and its target operation. Review the matching source row. For example,
an action that runs git status becomes a Process appeal with program and
argv, then a response row that reads exit and output. Put the subsequent
actions on that response row. Add a failure row and keep unknown effects
pending for reconciliation. The inventory never regenerates files or
converts shell text to argv.
