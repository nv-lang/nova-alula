# Machine: AgentChain

- machine: AgentChain
- revision: 1
- alula_version: 0.36
- language: en

## Types

```
AgentCall enum
  | Ask { instruction str, input str }
AgentRequest { call AgentCall }
AgentResult enum
  | Answered { answer str }
```

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| output | str | "" | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| agent | agent | service | — | — | — | — | attempts |

## States

- Initial state: Run

### Run — appeal
- Party: agent
- Request:

| request_field | expression |
|---|---|
| call | AgentCall.Ask { instruction: "echo", input: "sample" } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Answered { answer: reply } | | output = reply | Again |
| failure(reason) |  | output = text(reason) | Failed |

### Again — appeal
- Party: agent
- Request:

| request_field | expression |
|---|---|
| call | AgentCall.Ask { instruction: "echo", input: "sample" } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Answered { answer: reply } | | output = "${output}|${reply}" | Done |
| failure(reason) |  | output = text(reason) | Failed |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Failed | true | Refusal(FailCode.NoResult, output) |
