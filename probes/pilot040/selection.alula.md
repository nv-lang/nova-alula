# Machine: TargetedSelection

- machine: TargetedSelection
- revision: 1
- alula_version: 0.38
- language: en

## Input

| name | type | note |
|---|---|---|
| nova | str | pinned program |
| folder | str | private checkout |
| root | str | absolute module directory |
| filter_name | str | original test name |
| run_id | str | unique attempt identifier |
| replacement | str | preauthorized file stem |

- Invariant: input.filter_name != "" && input.replacement != "" && input.filter_name != input.replacement && input.run_id != ""

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| code | int | -1 | — |
| cut | bool | true | — |

## Parties

| name | kind | id | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| shell | service | process | — | — | — | — | attempts |

## States

- Initial state: Primary

### Primary — appeal
- Party: shell
- Request: ProcessRequest.RunIt { grant: "selection_primary", program: input.nova, argv: ["test", input.root, "--filter", input.filter_name, "--jobs", "1", "--timeout", "1200", "--run-id", input.run_id], folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } | | code = c<br>cut = !( !a && !b ) | Decide |
| failure(reason) | | | Failed |

### Decide — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 | | Done |
| !cut && code == 1 | | Replacement |
| else | | Failed |

### Replacement — appeal
- Party: shell
- Request: ProcessRequest.RunIt { grant: "selection_replacement", program: input.nova, argv: ["test", input.root, "--filter", input.replacement, "--jobs", "1", "--timeout", "1200"], folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } | | code = c<br>cut = !( !a && !b ) | Check |
| failure(reason) | | | Failed |

### Check — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 | | Replaced |
| else | | Failed |

### Done — end

### Replaced — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response("original") |
| Replaced | true | Response("replacement") |
| Failed | true | Refusal(FailCode.NoResult, "no confirmed selection") |
