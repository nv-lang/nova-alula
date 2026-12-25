# The providers of the executor: rights and tests

[Design](alula-036.md) · [Русский](executor-providers.ru.md)

The table of section 3 of the design: for each of the 13 declarations of the [host registry](../src/thin_host/registry.md) — what the provider touches, what right it needs and what check stands before its admission. The column "State" is honest: the real behaviour is not proven for all of them.

## How a provider enters the executor

| Class | Declaration | The way in the executor |
|---|---|---|
| pure | `sha256` | arguments and result, no rights; recomputed on replay |
| volatile read | `read_file`, `file_exists`, `list_dir`, `process_running`, `parse_agent` | the right to read the given root; on replay the answer is taken from the journal, the read is not repeated |
| acting | `write_file`, `move_file`, `delete_file`, `start_process`, `stop_process`, `run_command`, `acquire_lock` | the right to write in the root, or the right for a program; through the conditional admission (`src/durable/admit.nv`): the intention and the admission are on the disk before the effect, the result after it |

`parse_agent` is a call to a party-service (the cheap agent), not a read of a file: its answer goes through Request, reply and failure, and is taken from the journal on replay too.

## The table

| # | Provider | Touches | The right in the configuration | Through `admit` | The repeat after a stop | State |
|---|---|---|---|---|---|---|
| 1 | `read_file` | a file in the root | the root, for reading | no (a read) | from the journal | the tree is tested (`src/thin_host/thin_host_test.nv`); not by the executor |
| 2 | `write_file` | a file in the root | the root, for writing | yes | by the key of the intention: applied — not repeated | by the tree tests; not by the executor |
| 3 | `move_file` | two paths of one root | the root, for writing | yes | as #2; between mounting points refused | by the tree tests; not by the executor |
| 4 | `delete_file` | a file in the root | the root, for writing | yes | reconciled: the file is gone — applied | by the tree tests; not by the executor |
| 5 | `file_exists` | a file in the root | the root, for reading | no | from the journal | by the tree tests; not by the executor |
| 6 | `list_dir` | a folder in the root | the root, for reading | no | from the journal | by the tree tests; not by the executor |
| 7 | `start_process` | a process and its log | an allowed program, the log in the root | yes | by the pid of the result; without a confirmation — wait for the reconciliation | by the scripted answers; a real start without a shell and with a timeout — not |
| 8 | `stop_process` | a process | the same as #7 | yes | reconciled: the process is gone — applied | by the scripted answers; by a real signal — not |
| 9 | `process_running` | a process | reading about processes | no | from the journal | by the scripted answers; by a real pid — not |
| 10 | `run_command` | a process, stdout, stderr | an allowed program and argv | yes | as #7 | known: the dependency on `cmd /c` and the missing output (`src/battle_host/battle.nv`); not checked on Linux |
| 11 | `acquire_lock` | a lock file | the root, for writing | yes (the lock of the instance is its own: `src/durable/lock.nv`) | by the token | `try_exists` then write — not atomic; for the executor it is replaced by the `flock` of `lock.nv`. Not checked |
| 12 | `parse_agent` | the party-service "the cheap agent" | the access to the service | a call through Request/reply/failure | the answer from the journal; a lost reply — `Unknown`, a reconciliation | by the scripted answers; by a real service — not |
| 13 | `sha256` | nothing | none | no | recomputed (a pure operation needs its arguments only) | really computed (`std.crypto`); checked |

The column "State" is taken from the head of the module (`src/thin_host/thin_host.nv`: the tree is covered by tests, the scenario tools by scripted answers) and from the design; the author of the table did not run those tests in this step and did not count them.

## What must be proven before the executor admits them

1. `run_command` on Linux: an allowed program and argv without a shell, `cwd`, `stdin`, a timeout, separate limits of stdout and stderr, the exit code, the signs of truncation. In a truncated text the absence of a marker proves nothing.
2. `start_process` / `stop_process` / `process_running` on a real pid: a stop before and after the result is recorded; the repeat after a kill gives no second process.
3. `parse_agent`: a lost reply gives `Unknown`, not a refusal and not a success; the repeat does not call the service a second time.
4. The withdrawal of a right between the admission and the effect: the effect does not run, the intention is taken off, independent signals are kept.
5. `acquire_lock` of the registry: take it out of the way of the executor, or show that it is not used beside `lock.nv`.

Items 1–5 are not done: the table describes the rights and plans the checks; it does not replace them.
