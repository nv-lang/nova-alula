# Machine: Deploy

- machine: Deploy
- revision: 1
- alula_version: 0.37
- language: en

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| Branch | create_branch | service | — | — | — | — | branch_attempt |
| Archive | archive_branch | service | — | — | — | — | archive_attempt |

## Tools

```
close_agent_turn() acting
```

## States

- Initial state: Propose

### Propose — appeal
- Party: Branch
- Idle term: 5000

- Request:

| request_field | expression |
|---|---|
| branch | "draft-117" |
| sha | "expected-sha" |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Created |  |  | Verify |
| response: Conflict |  | close_agent_turn() | Occupied |
| failure(reason) |  |  | Failed |

### Verify — appeal
- Party: Archive

- Request:

| request_field | expression |
|---|---|
| name | "draft-117" |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Archived |  |  | Done |
| response: Missing |  |  | Failed |

### Done — end

### Occupied — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response("verified") |
| Occupied | true | Response("conflict") |
| Failed | true | Refusal(FailCode.NoResult, "service failure") |
