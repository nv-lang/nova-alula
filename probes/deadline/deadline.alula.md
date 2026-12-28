# Machine: Deadline

- machine: Deadline
- revision: 1
- alula_version: 0.37
- language: en

## Types

```alula
Delay { interval_ms int }
```

## Input

| name | type | note |
|---|---|---|
| interval | int | the term of the wait, in milliseconds |

- Invariant: input.interval >= 1 && input.interval <= 86400000

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| wakes | int | 0 | — |
| output | str | "" | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| timer | timer | service | — | — | — | — | attempts |

## States

- Initial state: Wait

### Wait — appeal
- Party: timer
- Request:

| request_field | expression |
|---|---|
| interval_ms | input.interval |

| Event | Condition | Actions | To |
|---|---|---|---|
| response(value) | | wakes += 1<br>output = value | Done |
| failure(reason) | | output = "failed" | Failed |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Failed | true | Refusal(FailCode.NoResult, output) |
