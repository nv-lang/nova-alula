# Machine: ProcessStand

- machine: ProcessStand
- revision: 1
- alula_version: 0.36
- language: en

## Types

```
ProcessCall enum
  | RunIt { grant str, program str, argv []str, folder str, stdin str }
ProcessRequest { call ProcessCall }
ProcessResult enum
  | Completed { code int, stdout_hex str, stderr_hex str, stdout_total int, stderr_total int, stdout_truncated bool, stderr_truncated bool }
```

## Input

| name | type | note |
|---|---|---|
| grant | str | exact name of the grant in the pinned manifest |
| program | str | the program to run |
| argv | []str | arguments |
| folder | str | working directory |
| stdin | str | input |

- Invariant: input.program != "" && input.folder != ""

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| code | int | -1 | — |
| output | str | "" | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| process | process | service | — | — | — | — | attempts |

## States

- Initial state: Run

### Run — appeal
- Party: process
- Request:

| request_field | expression |
|---|---|
| call | ProcessCall.RunIt { grant: input.grant, program: input.program, argv: input.argv, folder: input.folder, stdin: input.stdin } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>output = out | Done |
| failure(reason) |  | output = text(reason) | Failed |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Failed | true | Refusal(FailCode.NoResult, output) |
