# Machine: child

- machine: child
- revision: 1
- alula_version: 0.38
- language: en

Pure nested machine: no parties, no services, no tools. One operation computes the result and the
machine ends at once.

## Input

| name | type | note |
|---|---|---|
| value | int | the value of the parent |

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| output | int | 0 | — |

## States

- Initial state: Compute
- Error end: Errored

### Compute — operation

| Actions | To |
|---|---|
| output = input.value + 1 | Done |

### Done — end


### Errored — end
- On entry:
  - journal(all_data)

## Output

- Result: int

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Errored | true | Refusal(FailCode.NoResult, "child defect") |
