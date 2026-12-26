# Machine: ProcessStand

- machine: ProcessStand
- revision: 1
- alula_version: 0.36
- language: en

The stand of step 1 (the plan of the parties): one party, `process`, with two operations — run to the end and ask the
state — through the existing variant types. The request of an appeal is a record with the one field of the variant of the
call, each form with its own payload; the result is a variant. Nothing is run: the tests feed the answers.

## Types

```
ProcessCall enum
  | RunIt { program str, argument str, folder str }
  | QueryIt { identifier str }
ProcessRequest { call ProcessCall }
ProcessResult enum
  | Completed { code int, output str }
  | NotStarted { reason str }
  | State { identifier str, running bool }
```

## Input

| name | type | note |
|---|---|---|
| program | str | the program to run |
| argument | str | its single argument |
| folder | str | the working folder |
| identifier | str | the identifier of the started process — its own field, never the argument of the command |

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| code | int | -1 | — |
| output | str | "" | — |
| alive | bool | false | — |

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
| call | ProcessCall.RunIt { program: input.program, argument: input.argument, folder: input.folder } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, output: out } |  | code = c<br>output = out | Choice |
| response: NotStarted { reason: why } |  | output = why<br>code = -2 | Failed |
| failure(reason) |  | output = text(reason)<br>code = -3 | Failed |

### Choice — fork

| Condition | Actions | To |
|---|---|---|
| code == 0 |  | Ask |
| else |  | Failed |

### Ask — appeal
- Party: process
- Request:

| request_field | expression |
|---|---|
| call | ProcessCall.QueryIt { identifier: input.identifier } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: State { identifier: whom, running: live } |  | output = whom<br>alive = live | Verdict |
| failure(reason) |  | output = text(reason) | Failed |

### Verdict — fork

| Condition | Actions | To |
|---|---|---|
| alive |  | Done |
| else |  | Failed |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Failed | true | Refusal(FailCode.NoResult, output) |
