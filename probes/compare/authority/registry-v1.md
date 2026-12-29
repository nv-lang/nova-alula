# Host registry of the authority fixture, version 1

registry_version: 2
alula_version: 0.37
language: en

## Types

```alula
BranchInput { branch str, sha str }
BranchResult enum
  | Created
  | Conflict
```

## Tools

```alula
close_agent_turn() acting
```

## Tool metadata

| name | reads | writes |
|---|---|---|
| close_agent_turn | — | — |

## Services

| id | input | result |
|---|---|---|
| create_branch | BranchInput | BranchResult |
