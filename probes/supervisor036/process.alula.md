# Machine: ServiceLifetime

- machine: ServiceLifetime
- revision: 1
- alula_version: 0.36
- language: en

## Types

```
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

## Input

| name | type | note |
|---|---|---|
| program | str | the program to run |
| argv | []str | arguments |
| folder | str | working directory |
| stdin | str | input |

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| code | int | -1 | — |
| worker | str | "" | — |
| ready | bool | false | — |
| alive | bool | false | — |
| output | str | "" | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| process | process | service | — | — | — | — | attempts |
| http | http | service | — | — | — | — | checks |
| timer | timer | service | — | — | — | — | ticks |

## States

- Initial state: Run

### Run — appeal
- Party: process
- Request:

| request_field | expression |
|---|---|
| call | ProcessCall.StartIt { program: input.program, argv: input.argv, folder: input.folder, stdin: input.stdin } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Started { identifier: who } | | worker = who | Pause |
| failure(reason) |  | output = text(reason) | Failed |

### Pause — appeal
- Party: timer
- Request:

| request_field | expression |
|---|---|
| interval_ms | 350 |

| Event | Condition | Actions | To |
|---|---|---|---|
| response(value) | | | Inspect |
| failure(reason) |  | output = text(reason) | Failed |

### Inspect — appeal
- Party: process
- Request:

| request_field | expression |
|---|---|
| call | ProcessCall.StateOf { identifier: worker } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Observed { identifier: who, running: yes } | | alive = yes | Probe |
| failure(reason) |  | output = text(reason) | Failed |

### Probe — appeal
- Party: http
- Request:

| request_field | expression |
|---|---|
| resource | "health" |

| Event | Condition | Actions | To |
|---|---|---|---|
| response(value) | | ready = value.status == 200 | Stop |
| failure(reason) | | ready = false | Stop |

### Stop — appeal
- Party: process
- Request:

| request_field | expression |
|---|---|
| call | ProcessCall.StopIt { identifier: worker } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: StopRequested { identifier: who } | | | Join |
| failure(reason) |  | output = text(reason) | Failed |

### Join — appeal
- Party: process
- Request:

| request_field | expression |
|---|---|
| call | ProcessCall.WaitFor { identifier: worker } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>output = out | Check |
| failure(reason) |  | output = text(reason) | Failed |

### Check — fork

| Condition | Actions | To |
|---|---|---|
| ready && alive && code == 0 | | Done |
| else | | Failed |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(worker + ":" + text(alive) + ":" + output) |
| Failed | true | Refusal(FailCode.NoResult, output) |
