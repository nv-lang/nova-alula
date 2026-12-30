# Machine: EndlessRetry

- machine: EndlessRetry
- revision: 1
- alula_version: 0.38
- language: en

Repeated timeouts keep the same wait without issuing another request.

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
| failure(reason in [FailCode.Timeout]) |  |  | same |  |
| failure(reason) |  |  | Failed |  |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(require(reply)) |
| Failed | true | Refusal(FailCode.NoResult, "failed") |
