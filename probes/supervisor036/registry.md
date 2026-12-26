# Host registry


registry_version: 2
alula_version: 0.36
language: en

## Types

```alula
ProcessCall enum
  | RunIt { program str, argv []str, folder str, stdin str }
  | StartIt { program str, argv []str, folder str, stdin str }
  | StateOf { identifier str }
  | StopIt { identifier str }
  | WaitFor { identifier str }
ProcessRequest { call ProcessCall }
ProcessResult enum
  | Started { identifier str }
  | Observed { identifier str, running bool }
  | StopRequested { identifier str }
  | Completed { code int, stdout_hex str, stderr_hex str, stdout_total int, stderr_total int, stdout_truncated bool, stderr_truncated bool }
Delay { interval_ms int }
HttpGet { resource str }
HttpResponse { status int, body str }
```

## Services

| id | input | result |
|---|---|---|
| process | ProcessRequest | ProcessResult |
| timer | Delay | str |
| http | HttpGet | HttpResponse |
