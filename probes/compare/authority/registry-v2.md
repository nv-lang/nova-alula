# Host registry of the authority fixture, version 2

registry_version: 2
alula_version: 0.37
language: en

## Types

```alula
BranchInput { branch str, sha str }
BranchResult enum
  | Created
  | Conflict
ArchiveInput { name str }
ArchiveResult enum
  | Archived
  | Missing
```

## Tools

```alula
close_agent_turn() acting
```

## Tool metadata

| name | reads | writes |
|---|---|---|
| close_agent_turn | — | turns |

## Services

| id | input | result |
|---|---|---|
| create_branch | BranchInput | BranchResult |
| archive_branch | ArchiveInput | ArchiveResult |
