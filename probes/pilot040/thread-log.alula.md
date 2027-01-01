# Machine: ThreadLog

- machine: ThreadLog
- revision: 1
- alula_version: 0.38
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
| reviewer | str | reviewer thread identifier |
| program | str | the program to run |
| folder | str | working directory |

- Invariant: input.program != "" && input.folder != ""

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| cut | bool | false | — |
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
| call | ProcessCall.RunIt { grant: "log", program: input.program, argv: ["thread", "log", input.reviewer, "--all", "--json"], folder: input.folder, stdin: "" } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>cut = !( !a && !b )<br>output = out | Check |
| failure(reason) |  | output = text(reason) | Failed |

### Check — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 && output != "" | | Done |
| else | output = "log unavailable" | Failed |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Failed | true | Refusal(FailCode.NoResult, output) |
