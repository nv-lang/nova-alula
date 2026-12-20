# Machine: BranchProposal

- machine: BranchProposal
- revision: 1
- alula_version: 0.35
- language: en

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| Branch | create_branch | service | — | — | — | — | branch_attempt |

## States

- Initial state: Propose

### Propose — appeal
- Party: Branch
- Request:

| request_field | expression |
|---|---|
| branch | "draft-117" |
| sha | "expected-sha" |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Created { sha: actual_sha } | | | Done |
| response: Conflict { reason: why } | | | Occupied |
| failure(code) | | | Failed |

### Done — end

### Occupied — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response("created") |
| Occupied | true | Response("conflict") |
| Failed | true | Refusal(FailCode.NoResult, "service failure") |
