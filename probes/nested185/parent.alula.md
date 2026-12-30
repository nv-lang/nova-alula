# Machine: NestedParent

- machine: NestedParent
- revision: 1
- alula_version: 0.38
- language: en

Parent of the nested pair: one party of the kind `machine` calls `child` (`child.alula.md`). The input of
the call is the `## Input` of the called machine. The answer of the child is its typed result `int`.

## Input

| name | type | note |
|---|---|---|
| value | int | the value given to the child |

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| output | int | 0 | — |
| failure_text | str | "" | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| kid | child | machine child | — | — | — | — | child_attempt |

- Request limit: 1

## States

- Initial state: Call
- Error end: Errored

### Call — appeal
- Party: kid
- Request:

| request_field | expression |
|---|---|
| value | input.value |

| Event | Condition | Actions | To |
|---|---|---|---|
| response(outcome) |  | output = outcome | Done |
| failure(reason) |  | failure_text = text(reason) | Failed |

### Done — end

### Failed — end


### Errored — end
- On entry:
  - journal(all_data)

## Output

- Result: int

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Failed | true | Refusal(FailCode.NoResult, failure_text) |
| Errored | true | Refusal(FailCode.NoResult, "parent defect") |
