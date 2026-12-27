# Host registry

registry_version: 2
alula_version: 0.36
language: en

## Types

```alula
FilesCall enum
  | ReadIt { name str, offset int, limit int }
  | WriteIt { name str, text str }
  | MoveIt { name str, target str }
  | DeleteIt { name str }
FilesRequest { call FilesCall }
FilesResult enum
  | Read { hex str }
  | Changed { operation str }
```

## Services

| id | input | result |
|---|---|---|
| files | FilesRequest | FilesResult |
