# Choosing the next step for a queue

[По-русски](README.ru.md) · [Machine and host boundary](../../spec/alula-spec.en.md#7b-boundary-between-the-machine-engine-and-host)

Should a waiting task request a slot? [Admission](choose.alula.md) receives a single snapshot. The host supplies two observations. The fork picks the first matching rule.

| Backlog | Capacity | Answer | Meaning |
|---|---|---|---|
| `Empty` | `Full` | `Idle` | No task is waiting, so the first row wins |
| `Empty` | `Available` | `Idle` | No task is waiting |
| `Waiting` | `Full` | `Defer` | The task must wait for capacity |
| `Waiting` | `Available` | `Reserve` | Propose a reservation attempt |

Run this command from the package root.

```sh
alula test examples/admission -v
```

Four tests cover the table. The [fifth](missing-capacity.alula.test.json) checks that missing the required `capacity` field causes a refusal before selection. None of the tests sends a request.

## How flags can mislead

[SplitAdmission](flags.alula.md) deliberately models the same one-shot decision poorly. It takes flags one at a time through `free_input` and waits for a final `decide` signal. The [sixth test](mixed-observations.alula.test.json) reproduces the following history.

1. A task is waiting and all slots are taken. The machine receives `work_waiting`. The complete snapshot would yield `Defer`.
2. The executor restarts. The flag survives. Another worker has taken the task.
3. A slot opens and the queue is empty. The machine receives `slot_available`. The complete snapshot would yield `Idle`.
4. The `decide` signal combines the two flags. The machine proposes `Reserve` even though neither snapshot justified it.

The test reproduces a modeling error. Recovery restored the machine's memory faithfully. The snapshot source must ensure the observations belong together.

## When to use a signal

Keep each event that matters on its own. In [Echo](../echo.alula.md) each message increments the counter, and `close` ends the conversation. A user's confirmation and a subsequent revocation of permissions can also arrive separately. For a reply targeting a specific wait, the host checks the address of that opening before processing. See the [engine guide](../../src/engine/README.md#signal-receipts).

During review, ask what would change if two messages arrived in reverse order or a restart occurred between them. If only values from a single snapshot matter, pass them together. Independent events can use the same syntax. Review what each flag means. A compiler warning based on the number of signals would flag valid machines too.

## Who commits the write

The host correlates the snapshot with the task, its revision and the attempt. It follows the returned plan without repeating the conditions in `Choose`. For `Reserve` it atomically checks the task revision, permissions, ownership and available capacity when acquiring the slot. A competitor may have taken the slot since the observation.

Suppose a user confirms an action on a set of tasks. Replacing one task with another leaves the count unchanged. The host checks the identities and revisions of the confirmed tasks before writing. If they differ, the host reports a conflict. The machine decides whether to request confirmation again.

After a lost reply the host reconciles by the original key. Without evidence the outcome stays unknown. A confirmed reservation alone does not establish that execution started. The process machine chooses how to proceed from the observations, including conflicts. The one-shot machine here ends when it returns a plan.

The table is independent of the host language. Each runtime must support the tree version and the constructs it uses. A JavaScript decision profile alone does not provide service calls.
