# Machine: FilesStand

- machine: FilesStand
- revision: 1
- alula_version: 0.36
- language: en

## Types

```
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

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| output | str | "" | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| files | files | service | — | — | — | — | attempts |

## States

- Initial state: Run

### Run — appeal
- Party: files
- Request:

| request_field | expression |
|---|---|
| call | FilesCall.ReadIt { name: "one", offset: 1, limit: 3 } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Read { hex: out } | | output = out | Done |
| response: Changed { operation: op } | | output = "changed" | Done |
| failure(reason) |  | output = text(reason) | Failed |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Failed | true | Refusal(FailCode.NoResult, output) |
