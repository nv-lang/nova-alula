# Machine: SupplyDecision

- machine: SupplyDecision
- revision: 1
- alula_version: 0.38
- language: en

## Input

| name | type | note |
|---|---|---|
| free | int | available claims |
| pending | int | one if work is ready |
| repair | str | empty for ordinary work |

- Invariant: input.free >= 0 && input.pending >= 0

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| free | int | input.free | — |
| pending | int | input.pending | — |
| repair | str | input.repair | — |

## States

- Initial state: Decide
- Error end: Errored

### Decide — fork

| Condition | Actions | To |
|---|---|---|
| free < 0 \|\| free > 3 \|\| pending < 0 \|\| pending > 1 | | Fault |
| repair != "" && repair != "verified" | | Fault |
| repair == "verified" && pending == 0 | | Fault |
| free == 0 | | Full |
| pending == 0 | | Idle |
| repair == "verified" | | Recover |
| else | | Wake |

### Full — end

### Idle — end

### Fault — end

### Wake — end

### Recover — end

### Errored — end
- On entry:
  - journal(all_data)

## Output

- Result: str

| end | when | response |
|---|---|---|
| Full | true | Response("Full") |
| Idle | true | Response("Idle") |
| Fault | true | Response("Fault") |
| Wake | true | Response("Wake") |
| Recover | true | Response("Recover") |
| Errored | true | Refusal(FailCode.NoResult, "invalid state") |
