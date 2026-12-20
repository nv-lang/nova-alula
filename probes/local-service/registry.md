# Host registry

registry_version: 2
alula_version: 0.35
language: en

## Types

```alula
type BranchInput { branch str, sha str }
type BranchResult enum
  | Created { sha str }
  | Conflict { reason str }
```

## Services

| id | input | result |
|---|---|---|
| create_branch | BranchInput | BranchResult |
