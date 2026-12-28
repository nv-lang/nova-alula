# Host registry

registry_version: 2
alula_version: 0.37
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
