# Machine: Review

- machine: Review
- revision: 1
- alula_version: 0.38
- language: en

A review of one candidate: a party of the kind `machine` calls `child` (`child.alula.md`) for the
value of the candidate, then the machine waits in `Review` at a free input of the party `review`.
The signal `decide` carries the field `approved`: the machine ends at `Yes` or at `No`.

## Input

| name | type | note |
|---|---|---|
| candidate | str | the candidate under review |
| evidence | str | the evidence for the candidate |
| value | int | the value given to the child |

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| candidate | str | input.candidate | — |
| evidence | str | input.evidence | — |
| output | int | 0 | — |
| failure_text | str | "" | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| kid | child | machine child | — | — | — | — | child_attempt |
| reviewer | review | free_input | — | — | — | decide { approved bool } | — |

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
| response(outcome) |  | output = outcome | Review |
| failure(reason) |  | failure_text = text(reason) | Failed |

### Review — appeal
- Party: reviewer

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(decide { approved: verdict }) | verdict |  | Yes |
| signal(decide { approved: verdict }) | !verdict |  | No |

### Yes — end

### No — end

### Failed — end


### Errored — end
- On entry:
  - journal(all_data)

## Output

- Result: bool

| end | when | response |
|---|---|---|
| Yes | true | Response(true) |
| No | true | Response(false) |
| Failed | true | Refusal(FailCode.NoResult, failure_text) |
| Errored | true | Refusal(FailCode.NoResult, "review defect") |
