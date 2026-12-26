# Host registry (the stand of step 1: the typing probe of the party «process»)

registry_version: 2
alula_version: 0.36
language: en

## Types

```alula
ProcessCall enum
  | RunIt { program str, argument str, folder str }
  | QueryIt { identifier str }
ProcessRequest { call ProcessCall }
ProcessResult enum
  | Completed { code int, output str }
  | NotStarted { reason str }
  | State { identifier str, running bool }
```

## Services

| id | input | result |
|---|---|---|
| process | ProcessRequest | ProcessResult |
