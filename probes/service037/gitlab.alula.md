# Machine: GitLabStand

- machine: GitLabStand
- revision: 1
- alula_version: 0.37
- language: en

## Types

```alula
GitLabRequest enum
  | PipelineStatus { project int, pipeline int }
  | CreateIssue { project int, title str }
  | CloseIssue { project int, issue int }
GitLabResult enum
  | Pipeline { status str }
  | IssueCreated { iid int }
  | IssueClosed
  | NotFound
  | Forbidden
```

## Input

| name | type | note |
|---|---|---|
| request | GitLabRequest | operation |

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| output | str | "" | вЂ” |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| gitlab | gitlab | service | вЂ” | вЂ” | вЂ” | вЂ” | attempts |

## States

- Initial state: Send

### Send вЂ” appeal
- Party: gitlab
- Request: input.request

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Pipeline { status: s } |  | output = s | Done |
| response: IssueCreated { iid: n } |  | output = text(n) | Done |
| response: IssueClosed |  | output = "closed" | Done |
| response: Forbidden |  | | Failed |
| response: NotFound |  | | Failed |
| failure(reason) |  | | Failed |

### Done вЂ” end

### Failed вЂ” end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Failed | true | Refusal(FailCode.NoResult, output) |
