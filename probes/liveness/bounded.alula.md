# Machine: BoundedRetry

- machine: BoundedRetry
- revision: 1
- alula_version: 0.38
- language: en

The same failure, a bounded retry: a silent agent is asked again at most twice, then an explicit goal.

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| reply | ?str | none | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| agent | agent | agent(result str) | — | — | — | — | agent_attempt |

## States

- Initial state: Ask

### Ask — appeal
- Party: agent
- Idle term: 5000
- Request:

| request_field | expression |
|---|---|
| prompt | "the question" |

| Event | Condition | Actions | To | rerun |
|---|---|---|---|---|
| response(answer) |  | reply = answer | Done |  |
| failure(reason in [FailCode.Timeout]) |  |  | Ask2 |  |
| failure(reason) |  |  | Failed |  |

### Ask2 — appeal
- Party: agent
- Idle term: 5000
- Request:

| request_field | expression |
|---|---|
| prompt | "the question" |

| Event | Condition | Actions | To | rerun |
|---|---|---|---|---|
| response(answer) |  | reply = answer | Done |  |
| failure(reason in [FailCode.Timeout]) |  |  | Ask3 |  |
| failure(reason) |  |  | Failed |  |

### Ask3 — appeal
- Party: agent
- Idle term: 5000
- Request:

| request_field | expression |
|---|---|
| prompt | "the question" |

| Event | Condition | Actions | To | rerun |
|---|---|---|---|---|
| response(answer) |  | reply = answer | Done |  |
| failure(reason in [FailCode.Timeout]) |  |  | GaveUp |  |
| failure(reason) |  |  | Failed |  |

### GaveUp — end

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| GaveUp | true | Response("gave_up") |
| Done | true | Response(require(reply)) |
| Failed | true | Refusal(FailCode.NoResult, "failed") |
