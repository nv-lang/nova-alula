# Host registry


registry_version: 2
alula_version: 0.38
language: en

## Types

```alula
FilesCall enum
  | ReadIt { name str, offset int, limit int }
  | WriteIt { name str, text str }
  | MoveIt { name str, target str }
  | DeleteIt { name str }
  | ExistsIt { name str }
  | ListIt { names []str }
FilesRequest { call FilesCall }
FilesResult enum
  | Read { hex str, identity str }
  | Changed { operation str }
  | Exists { present bool }
  | Listed { names []str }
ProcessRequest enum
  | RunIt { grant str, program str, argv []str, folder str, stdin str }
ProcessResult enum
  | Completed { code int, stdout_hex str, stderr_hex str, stdout_total int, stderr_total int, stdout_truncated bool, stderr_truncated bool }
```

## Services

| id | input | result |
|---|---|---|
| process | ProcessRequest | ProcessResult |
| files | FilesRequest | FilesResult |
