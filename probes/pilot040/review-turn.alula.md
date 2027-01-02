# Machine: ReviewTurn

- machine: ReviewTurn
- revision: 5
- alula_version: 0.38
- language: en

## Types

```
Report { output str }
Receipt { key str, digest str, answer str }
Issue { prefix str, issued str, receipt str, completed str }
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
| repo | str | pinned by the owner |
| instance | str | pinned by the owner |
| generation | int | pinned by the owner |
| key | str | pinned by the owner |
| wave | int | pinned by the owner |
| slot | int | pinned by the owner |
| attempt | int | pinned by the owner |
| author_prompt | str | exact text from the protected issuance |
| author_record | Issue | protected author issuance |
| reviewer_record | Issue | protected reviewer issuance |
| author_issue | str | pinned by the owner |
| reviewer_issue | str | pinned by the owner |
| base | str | pinned by the owner |
| tree | str | pinned by the owner |
| rights | str | pinned by the owner |
| checks | str | pinned by the owner |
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
| sealing | bool | false | — |
| first_identity | str | "" | — |
| owner_identity | str | "" | — |
| owner_pin | str | "" | — |
| verified | bool | false | — |
| answer | str | "" | — |

## Parties

| name | kind | id | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| store | service | files | — | — | — | — | reads |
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
codexNote(payload str) -> bool
  { let method = wordAt(payload, "rawType"); let rpc = part(payload, "rawEvent"); let id = wordAt(payload, "providerThreadId"); let params = part(rpc, "params"); wordAt(payload, "providerId") == "codex" && id != "" && wordAt(rpc, "jsonrpc") == "2.0" && wordAt(rpc, "method") == method && ((method == "account/updated" && has(json_field(params, "authMode")) && has(json_field(params, "planType"))) || (method == "thread/readState/changed" && wordAt(params, "threadId") == id && has(json_field(params, "readState")))) }
threadNote(k str, payload str) -> bool =>
  (k == "thread/started" && payload == "{}") || (k == "provider/unhandled" && codexNote(payload)) ||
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
    if threadNote(k, payload) && threadScope(scope) { stage } else {
      if scopeMatches(scope, expected.turn) { afterTurn(stage, k, payload, expected) } else { ReviewStage.Invalid }
    }
  }
consumeEvent(s Progress, raw str, expected Expected) -> Progress
  { let n = numberAt(raw, "seq"); if s.stage == ReviewStage.Invalid || n <= s.last || wordAt(raw, "threadId") != expected.reviewer { Progress { stage: ReviewStage.Invalid, last: s.last } } else { Progress { stage: advance(s.stage, n, wordAt(raw, "type"), part(raw, "scope"), part(raw, "data"), expected), last: n } } }
scanLog(xs []str, expected Expected) -> Progress =>
  xs.fold(Progress { stage: ReviewStage.Empty, last: 0 }, |s, e| consumeEvent(s, e, expected))
history(raw str, reviewer str, turn str, request str, prompt str, answer str) -> bool
  { let xs = json_items(raw); has(xs) && scanLog(require(xs), Expected { reviewer: reviewer, turn: turn, request: request, prompt: prompt, answer: answer }).stage == ReviewStage.Finished }
spawnDigest(prefix str, prompt str) -> str =>
  sha256_text("{\"instruction\":\"PilotSpawn\",\"input\":\"" + sha256_text(prefix + "\n" + sha256_text(prompt)) + "\"}")
receiptMatches(d DecodeOutcome(Receipt), key str, pin str, actor str) -> bool =>
  match d { Accepted { value } => value.key == key && value.digest == pin && value.answer == actor, Rejected { path } => false }
issuedTo(record Issue, pin str, actor str, prompt str) -> bool =>
  record.prefix != "" && prompt != "" && spawnDigest(record.prefix, prompt) == pin && record.issued == sha256_text("pilot-" + pin + ":agent-1") && receiptMatches(decode(record.receipt), record.issued, pin, actor) && record.completed == "instance pilot-" + pin + "\nfinished Done\n" + actor + "\n"
issueSeal(r Issue) -> str =>
  sha256_text(sha256_text(r.prefix) + sha256_text(r.issued) + sha256_text(r.receipt) + sha256_text(r.completed))
subject(p str, e str, s str) -> str => p + " " + e + " " + s
```

## States

- Initial state: Pins

### Pins — fork

| Condition | Actions | To |
|---|---|---|
| is_lower_hex(input.patch, 64) && is_lower_hex(input.evidence, 64) && is_lower_hex(input.snapshot, 64) && is_lower_hex(input.repo, 64) && is_lower_hex(input.key, 64) && is_lower_hex(input.rights, 64) && is_lower_hex(input.checks, 64) | | Roles |
| else | | Unknown |

### Roles — fork

| Condition | Actions | To |
|---|---|---|
| is_ascii_word(input.instance, 128) && is_ascii_word(input.author, 128) && is_ascii_word(input.reviewer, 128) && is_lower_hex(input.author_issue, 64) && is_lower_hex(input.reviewer_issue, 64) && input.author_issue != input.reviewer_issue && input.generation > 0 && input.wave > 0 && input.slot > 0 && input.attempt > 0 | | Revisions |
| else | | Unknown |

### Revisions — fork

| Condition | Actions | To |
|---|---|---|
| is_lower_hex(input.base, 40) && is_lower_hex(input.tree, 40) | | Evidence |
| is_lower_hex(input.base, 64) && is_lower_hex(input.tree, 64) | | Evidence |
| else | | Unknown |

### Evidence — fork

| Condition | Actions | To |
|---|---|---|
| input.evidence == sha256_text("alula-review-v2" + "\n" + input.repo + "\n" + input.instance + "\n" + text(input.generation) + "\n" + input.key + "\n" + text(input.wave) + "\n" + text(input.slot) + "\n" + text(input.attempt) + "\nauthor\n" + input.author + "\n" + input.author_issue + "\nreviewer\n" + input.reviewer + "\n" + input.reviewer_issue + "\n" + sha256_text(input.prompt) + "\n" + input.base + "\n" + input.tree + "\n" + input.patch + "\n" + input.rights + "\n" + input.checks + "\n" + input.snapshot) | | Issuance |
| else | | Unknown |

### Issuance — fork

| Condition | Actions | To |
|---|---|---|
| input.author != input.parent && issuedTo(input.author_record, input.author_issue, input.author, input.author_prompt) && issuedTo(input.reviewer_record, input.reviewer_issue, input.reviewer, input.prompt) | owner_pin = sha256_text("alula-owner-v1\n" + input.evidence + sha256_text(input.parent) + sha256_text(input.server) + sha256_text(input.project) + sha256_text(input.host) + sha256_text(input.program) + sha256_text(input.folder) + sha256_text(input.turn) + sha256_text(input.request) + issueSeal(input.author_record) + issueSeal(input.reviewer_record)) | ReadOwner |
| else | | Unknown |

### ReadOwner — appeal
- Party: store
- Request: FilesRequest { call: FilesCall.ReadIt { name: "owner", offset: 0, limit: 65 } }

| Event | Condition | Actions | To |
|---|---|---|---|
| response: Read { hex: data_hex, identity: ident } | | body = hex_to_text(data_hex)<br>owner_identity = ident | MatchOwner |
| response: Changed { operation: op } | | | Unknown |
| response: Exists { present: exists } | | | Unknown |
| response: Listed { names: items } | | | Unknown |
| failure(reason) | | | Unknown |

### MatchOwner — fork

| Condition | Actions | To |
|---|---|---|
| !has(body) | | Unknown |
| require(body) != owner_pin | | Unknown |
| owner_identity == "" | | Unknown |
| !sealing | first_identity = owner_identity | Owner |
| owner_identity == first_identity | | Done |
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
| verified && sealing | | ReadOwner |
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
| !cut && code == 0 && has(body) && require(body) == observed | sealing = true | Owner |
| else | | Unknown |

### Done — end

### Unknown — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(answer) |
| Unknown | true | Refusal(FailCode.NoResult, "unconfirmed review") |
