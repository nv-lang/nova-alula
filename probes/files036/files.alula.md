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
  | ExistsIt { name str }
  | ListIt { names []str }
FilesRequest { call FilesCall }
FilesResult enum
  | Read { hex str, identity str }
  | Changed { operation str }
  | Exists { present bool }
  | Listed { names []str }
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
| response: Read { hex: out, identity: ident } | | output = ident + ":" + out | Done |
| response: Changed { operation: op } | | output = "changed" | Done |
| response: Exists { present: exists } | | output = text(exists) | Done |
| response: Listed { names: items } | | output = items[0] + ":" + items[1] | Done |
| failure(reason) |  | output = text(reason) | Failed |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(output) |
| Failed | true | Refusal(FailCode.NoResult, output) |
