# Machine: SplitAdmission

- machine: SplitAdmission
- revision: 1
- alula_version: 0.35
- language: en

Counterexample for a one-shot decision. These flags can come from different
observations. A restart preserves both the flags and the mistake.

## Types

```alula
type Plan enum Idle | Defer | Reserve
```

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| saw_work | bool | false | — |
| saw_slot | bool | false | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| observer | observer | free_input | — | — | — | work_waiting, slot_available, decide | — |

## States

- Initial state: Collect

### Collect — appeal
- Party: observer

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(work_waiting) | | saw_work = true | same |
| signal(slot_available) | | saw_slot = true | same |
| signal(decide) | | | Choose |

### Choose — fork

| Condition | Actions | To |
|---|---|---|
| !saw_work | | NoWork |
| !saw_slot | | NoSlot |
| else | | TryReserve |

### NoWork — end

### NoSlot — end

### TryReserve — end

## Output

- Result: Plan

| end | when | response |
|---|---|---|
| NoWork | true | Response(Plan.Idle) |
| NoSlot | true | Response(Plan.Defer) |
| TryReserve | true | Response(Plan.Reserve) |
