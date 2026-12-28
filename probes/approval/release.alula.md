# Machine: ReleaseGate

- machine: ReleaseGate
- revision: 1
- alula_version: 0.37
- language: en

## Types

```alula
DecisionRequest { subject str }
```

## Input

| name | type | note |
|---|---|---|
| version | str | release candidate |

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| output | str | "" | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| review | review | service | — | — | — | — | attempts |

## States

- Initial state: Review

### Review — appeal
- Party: review
- Request:

| request_field | expression |
|---|---|
| subject | input.version |

| Event | Condition | Actions | To |
|---|---|---|---|
| response(value) | | output = value | Decide |
| failure(reason) | | output = "cancelled" | Rejected |

### Decide — fork

| Condition | Actions | To |
|---|---|---|
| output == "approve" | | Approved |
| else | | Rejected |

### Approved — end

### Rejected — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Approved | true | Response(output) |
| Rejected | true | Response(output) |
