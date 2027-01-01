# Machine: ChildLifecycle

- machine: ChildLifecycle
- revision: 1
- alula_version: 0.38
- language: en

## Input

| name | type | note |
|---|---|---|
| tickets | []str | ordered owner reservations |
| required | int | expected count fixed before starting |
| program | str | pinned lifecycle executable |
| folder | str | pinned working directory |

- Invariant: input.program != "" && input.folder != ""

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| index | int | 0 | — |
| started | []int | [] | — |
| incomplete | bool | false | — |
| op | str | "spawn" | — |
| ok | bool | false | — |
| receipt | ?str | none | — |

## Parties

| name | kind | id | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| worker | service | process | — | — | — | — | attempts |

## States

- Initial state: Plan

### Plan — fork

| Condition | Actions | To |
|---|---|---|
| !(input.required >= 1 && input.required <= 3 && input.required == length(input.tickets)) | | Unknown |
| else | | Validate |

### Validate — fork

| Condition | Actions | To |
|---|---|---|
| index == input.required | index = 0 | Invoke |
| input.tickets[index] == "" | | Unknown |
| index > 0 && input.tickets[index] == input.tickets[0] | | Unknown |
| index == 2 && input.tickets[index] == input.tickets[1] | | Unknown |
| else | index = index + 1 | Validate |

### Invoke — appeal

- Party: worker
- Request: ProcessRequest.RunIt { grant: op + text(index), program: input.program, argv: [op, input.tickets[index]], folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } | | ok = c == 0 && !a && !b<br>receipt = hex_to_text(out) | Check |
| failure(reason) | | | Miss |

### Check — fork

| Condition | Actions | To |
|---|---|---|
| ok && has(receipt) | | Match |
| else | | Miss |

### Match — fork

| Condition | Actions | To |
|---|---|---|
| require(receipt) == op + ":" + input.tickets[index] | | Advance |
| else | | Miss |

### Miss — fork

| Condition | Actions | To |
|---|---|---|
| op == "spawn" | incomplete = true | NextSpawn |
| else | incomplete = true | NextChild |

### NextSpawn — fork

| Condition | Actions | To |
|---|---|---|
| index + 1 < input.required | index = index + 1 | Invoke |
| else | index = 0<br>op = "wait" | Select |

### Select — fork

| Condition | Actions | To |
|---|---|---|
| index == input.required && !incomplete | | Closed |
| index == input.required | | Unknown |
| started.any{\|i\| i == index} | | Invoke |
| else | | NextChild |

### NextChild — fork

| Condition | Actions | To |
|---|---|---|
| else | index = index + 1<br>op = "wait" | Select |

### Advance — fork

| Condition | Actions | To |
|---|---|---|
| op == "spawn" | started.push(index) | NextSpawn |
| op == "wait" | op = "archive" | Invoke |
| op == "archive" | op = "stop" | Invoke |
| op == "stop" | op = "clean" | Invoke |
| op == "clean" | op = "verify" | Invoke |
| op == "verify" | | NextChild |
| else | | Unknown |

### Closed — end

### Unknown — end

## Output

- Result: []str

| end | when | response |
|---|---|---|
| Closed | true | Response(input.tickets) |
| Unknown | true | Refusal(FailCode.NoResult, "unconfirmed child lifecycle") |
