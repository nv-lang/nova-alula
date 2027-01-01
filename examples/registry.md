# Host registry

registry_version: 2
alula_version: 0.38
language: en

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

## Services

| id | input | result |
|---|---|---|
| gitlab | GitLabRequest | GitLabResult |

## Tools

```alula
close_agent_turn() acting -> nothing
```

## Tool metadata

| name | reads | writes |
|---|---|---|
| close_agent_turn | — | — |
