# Machine: Admission

- machine: Admission
- revision: 1
- alula_version: 0.35
- language: en

The host supplies observations from one queue revision. Reserve asks the host
to try to acquire a slot for the observed task. Only the host can confirm it.

## Types

```alula
type Backlog enum Empty | Waiting
type Capacity enum Full | Available
type Plan enum Idle | Defer | Reserve
```

## Input

| name | type | note |
|---|---|---|
| backlog | Backlog | Whether there is a waiting task |
| capacity | Capacity | Whether there is a free slot |

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| backlog | Backlog | input.backlog | — |
| capacity | Capacity | input.capacity | — |

## States

- Initial state: Choose

### Choose — fork

| Condition | Actions | To |
|---|---|---|
| backlog == Backlog.Empty | | NoWork |
| capacity == Capacity.Full | | NoSlot |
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
