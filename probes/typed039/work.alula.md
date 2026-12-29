# Machine: TypedWork

- machine: TypedWork
- revision: 1
- alula_version: 0.38
- language: en

## Types

```alula
Work { stage str, slot int, attempt int, wave int, model str, effort str }
```

## Input

| name | type | note |
|---|---|---|
| stage | str | task |
| slot | int | task |
| attempt | int | task |
| wave | int | task |
| model | str | task |
| effort | str | task |

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| output | int | 0 | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| perform | perform | service | — | — | — | — | attempts |

## States

- Initial state: Wait

### Wait — appeal
- Party: perform
- Request:

| request_field | expression |
|---|---|
| stage | input.stage |
| slot | input.slot |
| attempt | input.attempt |
| wave | input.wave |
| model | input.model |
| effort | input.effort |

| Event | Condition | Actions | To |
|---|---|---|---|
| response(value) | | output = value | Done |
| failure(reason) | |  | Failed |

### Done — end

### Failed — end

## Output

- Result: int

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Failed | true | Refusal(FailCode.NoResult, "failed") |
