# Host registry

registry_version: 2
alula_version: 0.36
language: en

## Types

```alula
BranchInput { branch str, sha str }
BranchResult enum
  | Created { sha str }
  | Conflict { reason str }
```

## Services

| id | input | result |
|---|---|---|
| create_branch | BranchInput | BranchResult |
