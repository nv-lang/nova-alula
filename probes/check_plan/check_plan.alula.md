# Machine: CheckPlan

- machine: CheckPlan
- revision: 1
- alula_version: 0.38
- language: en

A named plan of exact checks (probes/check_plan/README.md). The host pins one grant manifest
and passes an ordered list of checks; every check names a grant of that manifest and the five
fields the grant must match. The machine sends the checks one at a time, in order, through the
ordinary Process party (one in flight, never a worker or a pool). It stops at the first check that exits with a nonzero code or whose
output was cut by the limits. A check that wrote to stderr is not a stop: only the code and
the truncation flags decide. The plan id and the fingerprint of the plan are carried in the
input and repeated in the result.

## Types

```
Check { name str, grant str, program str, argv []str, folder str, stdin str }
CheckResult { ordinal int, name str, grant str, outcome ProcessResult }
PlanResult { plan_id str, fingerprint str, total int, results []CheckResult, reason str }
ProcessCall enum
  | RunIt { grant str, program str, argv []str, folder str, stdin str }
ProcessRequest { call ProcessCall }
ProcessResult enum
  | Completed { code int, stdout_hex str, stderr_hex str, stdout_total int, stderr_total int, stdout_truncated bool, stderr_truncated bool }
```

## Input

| name | type | note |
|---|---|---|
| plan_id | str | the name of the plan, repeated in the result |
| fingerprint | str | the fingerprint of the plan file, repeated in the result |
| checks | []Check | the ordered checks |

An empty plan ends with `Errored` and `total 0`; no check is sent.

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| plan_id | str | input.plan_id | — |
| fingerprint | str | input.fingerprint | — |
| checks | []Check | input.checks | — |
| index | int | 0 | — |
| results | []CheckResult | [] | — |
| complete | bool | false | — |
| reason | str | "" | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| process | process | service | — | — | — | — | attempts |

## States

- Initial state: Start

### Start — fork

| Condition | Actions | To |
|---|---|---|
| length(checks) == 0 | reason = "empty plan" | Errored |
| else |  | Run |

### Run — appeal
- Party: process

- Request:

| request_field | expression |
|---|---|
| call | ProcessCall.RunIt { grant: checks[index].grant, program: checks[index].program, argv: checks[index].argv, folder: checks[index].folder, stdin: checks[index].stdin } |

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | results.push(CheckResult { ordinal: index + 1, name: checks[index].name, grant: checks[index].grant, outcome: ProcessResult.Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } })<br>complete = c == 0 && !a && !b<br>index = index + 1 | Judge |
| failure(why) |  | reason = text(why) | Errored |

### Judge — fork

| Condition | Actions | To |
|---|---|---|
| !complete |  | Failed |
| index == length(checks) |  | Passed |
| else |  | Run |

### Passed — end

### Failed — end

### Errored — end

## Output

- Result: PlanResult

| end | when | response |
|---|---|---|
| Passed | true | Response(PlanResult { plan_id: plan_id, fingerprint: fingerprint, total: length(checks), results: results, reason: reason }) |
| Failed | true | Response(PlanResult { plan_id: plan_id, fingerprint: fingerprint, total: length(checks), results: results, reason: reason }) |
| Errored | true | Refusal(FailCode.NoResult, reason) |
