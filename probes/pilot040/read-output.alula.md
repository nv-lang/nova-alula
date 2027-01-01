# Machine: ReadOutput

- machine: ReadOutput
- revision: 1
- alula_version: 0.38
- language: en

## Types

```
Report { output str }
```

## Input

| name | type | note |
|---|---|---|
| argv | []str | exact argument vector |
| expected | str | expected nonempty report |
| program | str | the program to run |
| folder | str | working directory |

- Invariant: input.program != "" && input.folder != "" && input.expected != ""

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| cut | bool | false | — |
| code | int | -1 | — |
| body | ?str | none | — |
| verified | bool | false | — |

## Parties

| name | kind | id | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| shell | service | process | — | — | — | — | attempts |

## Functions

```
matches(d DecodeOutcome(Report), expected str) -> bool => match d { Accepted { value } => value.output == expected, Rejected { path } => false }
```

## States

- Initial state: Run

### Run — appeal
- Party: shell
- Request: ProcessRequest.RunIt { grant: "read", program: input.program, argv: input.argv, folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>cut = !( !a && !b )<br>body = hex_to_text(out) | Check |
| failure(reason) |  |  | Failed |

### Check — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 && has(body) | verified = matches(decode(require(body)), input.expected) | Compare |
| else | | Failed |

### Compare — fork

| Condition | Actions | To |
|---|---|---|
| verified | | Done |
| else | | Failed |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(input.expected) |
| Failed | true | Refusal(FailCode.NoResult, "unverified report") |
