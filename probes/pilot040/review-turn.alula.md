# Machine: ReviewTurn

- machine: ReviewTurn
- revision: 3
- alula_version: 0.38
- language: en

## Types

```
Report { output str }
Expected { reviewer str, turn str, request str, prompt str, answer str }
ReviewStage enum Empty | Requested | Started | Admitted | Answered | Finished | Invalid
Progress { stage ReviewStage, last int }
```

## Input

| name | type | note |
|---|---|---|
| program | str | pinned by the owner |
| folder | str | pinned by the owner |
| reviewer | str | pinned by the owner |
| author | str | pinned by the owner |
| parent | str | pinned by the owner |
| project | str | pinned by the owner |
| server | str | pinned by the owner |
| host | str | pinned by the owner |
| turn | str | pinned by the owner |
| request | str | pinned by the owner |
| prompt | str | pinned by the owner |
| patch | str | pinned by the owner |
| evidence | str | pinned by the owner |
| snapshot | str | pinned by the owner |

- Invariant: input.program != "" && input.folder != "" && input.reviewer != "" && input.author != "" && input.parent != "" && input.project != "" && input.host != "" && input.server != "" && input.turn != "" && input.request != "" && input.prompt != "" && input.patch != "" && input.evidence != "" && input.snapshot != "" && input.author != input.reviewer && input.parent != input.reviewer

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| cut | bool | false | — |
| code | int | -1 | — |
| body | ?str | none | — |
| observed | str | "" | — |
| verified | bool | false | — |
| answer | str | "" | — |

## Parties

| name | kind | id | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| reader | service | process | — | — | — | — | attempts |

## Functions

```
stringValue(d DecodeOutcome(str)) -> str => match d { Accepted { value } => value, Rejected { path } => "" }
numberValue(d DecodeOutcome(int)) -> int => match d { Accepted { value } => value, Rejected { path } => -1 }
part(raw str, key str) -> str => json_field(raw, key) ?? ""
wordAt(raw str, key str) -> str => stringValue(decode(part(raw, key)))
numberAt(raw str, key str) -> int => numberValue(decode(part(raw, key)))
origin(raw str, server str, parent str, project str, host str) -> bool
  { let owner = part(raw, "thread"); wordAt(raw, "serverId") == server && wordAt(owner, "id") == parent && wordAt(part(raw, "project"), "id") == project && wordAt(part(owner, "environment"), "hostId") == host }
bound(raw str, reviewer str, parent str, project str, host str) -> bool
  { let child = part(raw, "thread"); wordAt(child, "id") == reviewer && wordAt(child, "parentThreadId") == parent && wordAt(child, "status") == "idle" && numberAt(child, "queuedMessageCount") == 0 && wordAt(child, "projectId") == project && wordAt(part(raw, "environment"), "hostId") == host }
report(d DecodeOutcome(Report)) -> str => match d { Accepted { value } => value.output, Rejected { path } => "" }
singleText(xs []str, prompt str) -> bool =>
  length(xs) == 1 && wordAt(xs[0], "type") == "text" && wordAt(xs[0], "text") == prompt && (!has(json_field(xs[0], "mentions")) || part(xs[0], "mentions") == "[]")
issued(raw str, request str, prompt str) -> bool
  { let xs = json_items(part(raw, "input")); wordAt(raw, "source") == "spawn" && wordAt(raw, "requestId") == request && has(xs) && singleText(require(xs), prompt) }
threadNote(k str) -> bool =>
  k == "client/thread/start" || k == "system/thread-provisioning" || k == "thread/identity" || k == "thread/extensionState/updated" || k == "provider.env-resolved" || k == "thread/name/updated"
turnNote(k str) -> bool =>
  k == "item/started" || k == "item/reasoning/textDelta" || k == "item/agentMessage/delta" || k == "thread/contextWindowUsage/updated" || k == "thread/tokenUsage/updated"
otherItem(k str) -> bool =>
  k == "reasoning" || k == "commandExecution" || k == "fileRead" || k == "planSteps"
afterItem(stage ReviewStage, item str, answer str) -> ReviewStage
  { let k = wordAt(item, "type"); if k == "agentMessage" && stage == ReviewStage.Admitted && wordAt(item, "text") == answer { ReviewStage.Answered } else { if otherItem(k) && stage == ReviewStage.Admitted { stage } else { ReviewStage.Invalid } } }
afterTurn(stage ReviewStage, k str, payload str, expected Expected) -> ReviewStage =>
  if k == "turn/started" && stage == ReviewStage.Requested { ReviewStage.Started } else {
    if k == "turn/input/accepted" && stage == ReviewStage.Started && wordAt(payload, "clientRequestId") == expected.request { ReviewStage.Admitted } else {
      if k == "item/completed" { afterItem(stage, part(payload, "item"), expected.answer) } else {
        if k == "turn/completed" && stage == ReviewStage.Answered && wordAt(payload, "status") == "completed" { ReviewStage.Finished } else {
          if turnNote(k) && (stage == ReviewStage.Started || stage == ReviewStage.Admitted || stage == ReviewStage.Answered) { stage } else { ReviewStage.Invalid }
        }
      }
    }
  }
scopeMatches(scope str, turn str) -> bool =>
  wordAt(scope, "turnId") == turn && (!has(json_field(scope, "kind")) || wordAt(scope, "kind") == "turn")
threadScope(scope str) -> bool => wordAt(scope, "kind") == "thread" && !has(json_field(scope, "turnId"))
opening(seq int, k str, scope str, payload str, expected Expected) -> ReviewStage =>
  if seq == 1 && k == "client/turn/requested" && (scope == "" || threadScope(scope) || scopeMatches(scope, expected.turn)) && issued(payload, expected.request, expected.prompt) { ReviewStage.Requested } else { ReviewStage.Invalid }
advance(stage ReviewStage, seq int, k str, scope str, payload str, expected Expected) -> ReviewStage =>
  if stage == ReviewStage.Empty { opening(seq, k, scope, payload, expected) } else {
    if threadNote(k) && threadScope(scope) { stage } else {
      if scopeMatches(scope, expected.turn) { afterTurn(stage, k, payload, expected) } else { ReviewStage.Invalid }
    }
  }
consumeEvent(s Progress, raw str, expected Expected) -> Progress
  { let n = numberAt(raw, "seq"); if s.stage == ReviewStage.Invalid || n <= s.last || wordAt(raw, "threadId") != expected.reviewer { Progress { stage: ReviewStage.Invalid, last: s.last } } else { Progress { stage: advance(s.stage, n, wordAt(raw, "type"), part(raw, "scope"), part(raw, "data"), expected), last: n } } }
scanLog(xs []str, expected Expected) -> Progress =>
  xs.fold(Progress { stage: ReviewStage.Empty, last: 0 }, |s, e| consumeEvent(s, e, expected))
history(raw str, reviewer str, turn str, request str, prompt str, answer str) -> bool
  { let xs = json_items(raw); has(xs) && scanLog(require(xs), Expected { reviewer: reviewer, turn: turn, request: request, prompt: prompt, answer: answer }).stage == ReviewStage.Finished }
subject(p str, e str, s str) -> str => p + " " + e + " " + s
```

## States

- Initial state: Pins

### Pins — fork

| Condition | Actions | To |
|---|---|---|
| is_lower_hex(input.patch, 64) && is_lower_hex(input.evidence, 64) && is_lower_hex(input.snapshot, 64) | | Owner |
| else | | Unknown |

### Owner — appeal
- Party: reader
- Request: ProcessRequest.RunIt { grant: "status", program: input.program, argv: ["status", "--json"], folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>cut = !( !a && !b )<br>body = hex_to_text(out) | OwnerDecode |
| failure(reason) |  |  | Unknown |

### OwnerDecode — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 && has(body) | verified = origin(require(body), input.server, input.parent, input.project, input.host) | OwnerCheck |
| else | | Unknown |

### OwnerCheck — fork

| Condition | Actions | To |
|---|---|---|
| verified | | Inspect |
| else | | Unknown |

### Inspect — appeal
- Party: reader
- Request: ProcessRequest.RunIt { grant: "show", program: input.program, argv: ["thread", "show", input.reviewer, "--json"], folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>cut = !( !a && !b )<br>body = hex_to_text(out) | InspectDecode |
| failure(reason) |  |  | Unknown |

### InspectDecode — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 && has(body) | verified = bound(require(body), input.reviewer, input.parent, input.project, input.host) | InspectCheck |
| else | | Unknown |

### InspectCheck — fork

| Condition | Actions | To |
|---|---|---|
| verified | | Read |
| else | | Unknown |

### Read — appeal
- Party: reader
- Request: ProcessRequest.RunIt { grant: "output", program: input.program, argv: ["thread", "output", input.reviewer, "--json"], folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>cut = !( !a && !b )<br>body = hex_to_text(out) | ReadDecode |
| failure(reason) |  |  | Unknown |

### ReadDecode — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 && has(body) | answer = report(decode(require(body))) | ReadCheck |
| else | | Unknown |

### ReadCheck — fork

| Condition | Actions | To |
|---|---|---|
| answer == "ALULA_ACCEPT " + subject(input.patch, input.evidence, input.snapshot) \|\| answer == "ALULA_REJECT " + subject(input.patch, input.evidence, input.snapshot) | | History |
| else | | Unknown |

### History — appeal
- Party: reader
- Request: ProcessRequest.RunIt { grant: "log", program: input.program, argv: ["thread", "log", input.reviewer, "--all", "--json"], folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>cut = !( !a && !b )<br>body = hex_to_text(out) | HistoryDecode |
| failure(reason) |  |  | Unknown |

### HistoryDecode — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 && has(body) | verified = history(require(body), input.reviewer, input.turn, input.request, input.prompt, answer) | HistoryCheck |
| else | | Unknown |

### HistoryCheck — fork

| Condition | Actions | To |
|---|---|---|
| verified | observed = require(body) | Confirm |
| else | | Unknown |

### Confirm — appeal
- Party: reader
- Request: ProcessRequest.RunIt { grant: "show", program: input.program, argv: ["thread", "show", input.reviewer, "--json"], folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>cut = !( !a && !b )<br>body = hex_to_text(out) | ConfirmDecode |
| failure(reason) |  |  | Unknown |

### ConfirmDecode — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 && has(body) | verified = bound(require(body), input.reviewer, input.parent, input.project, input.host) | ConfirmCheck |
| else | | Unknown |

### ConfirmCheck — fork

| Condition | Actions | To |
|---|---|---|
| verified | | RepeatOutput |
| else | | Unknown |

### RepeatOutput — appeal
- Party: reader
- Request: ProcessRequest.RunIt { grant: "output", program: input.program, argv: ["thread", "output", input.reviewer, "--json"], folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>cut = !( !a && !b )<br>body = hex_to_text(out) | RepeatOutputCheck |
| failure(reason) |  |  | Unknown |

### RepeatOutputCheck — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 && has(body) && report(decode(require(body))) == answer | | RepeatHistory |
| else | | Unknown |

### RepeatHistory — appeal
- Party: reader
- Request: ProcessRequest.RunIt { grant: "log", program: input.program, argv: ["thread", "log", input.reviewer, "--all", "--json"], folder: input.folder, stdin: "" }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Completed { code: c, stdout_hex: out, stderr_hex: err, stdout_total: n, stderr_total: m, stdout_truncated: a, stderr_truncated: b } |  | code = c<br>cut = !( !a && !b )<br>body = hex_to_text(out) | RepeatHistoryCheck |
| failure(reason) |  |  | Unknown |

### RepeatHistoryCheck — fork

| Condition | Actions | To |
|---|---|---|
| !cut && code == 0 && has(body) && require(body) == observed | | Done |
| else | | Unknown |

### Done — end

### Unknown — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(answer) |
| Unknown | true | Refusal(FailCode.NoResult, "unconfirmed review") |
