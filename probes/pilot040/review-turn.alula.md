# Machine: ReviewTurn

- machine: ReviewTurn
- revision: 1
- alula_version: 0.38
- language: en

## Types

```
ThreadInfo { id str, parentThreadId str, status str, queuedMessageCount int, projectId str }
Environment { hostId str }
Project { id str }
OwnerThread { id str, environment Environment }
Status { serverId str, project Project, thread OwnerThread }
View { thread ThreadInfo, environment Environment }
Report { output str }
Scope { turnId str }
TextItem { type str, text str }
Requested { requestId str, source str, input []TextItem }
Started { }
AcceptedInput { clientRequestId str }
Message { item TextItem }
Finished { status str }
BeforeTurn { seq int, threadId str, type str, data Requested }
BeginTurn { seq int, threadId str, scope Scope, type str }
RequestedEvent { seq int, threadId str, scope Scope, type str, data Requested }
StartedEvent { seq int, threadId str, scope Scope, type str, data Started }
AcceptedInputEvent { seq int, threadId str, scope Scope, type str, data AcceptedInput }
MessageEvent { seq int, threadId str, scope Scope, type str, data Message }
FinishedEvent { seq int, threadId str, scope Scope, type str, data Finished }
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
| verified | bool | false | — |
| answer | str | "" | — |

## Parties

| name | kind | id | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| reader | service | process | — | — | — | — | attempts |

## Functions

```
origin(d DecodeOutcome(Status), server str, parent str, project str, host str) -> bool => match d { Accepted { value } => value.serverId == server && value.thread.id == parent && value.project.id == project && value.thread.environment.hostId == host, Rejected { path } => false }
bound(d DecodeOutcome(View), reviewer str, parent str, project str, host str) -> bool => match d { Accepted { value } => value.thread.id == reviewer && value.thread.parentThreadId == parent && value.thread.status == "idle" && value.thread.queuedMessageCount == 0 && value.thread.projectId == project && value.environment.hostId == host, Rejected { path } => false }
report(d DecodeOutcome(Report)) -> str => match d { Accepted { value } => value.output, Rejected { path } => "" }
issued(r Requested, request str, prompt str) -> bool => r.source == "spawn" && r.requestId == request && r.input == [TextItem { type: "text", text: prompt }]
tailMatches(a AcceptedInputEvent, m MessageEvent, f FinishedEvent, reviewer str, turn str, request str, answer str) -> bool => a.threadId == reviewer && m.threadId == reviewer && f.threadId == reviewer && a.scope.turnId == turn && m.scope.turnId == turn && f.scope.turnId == turn && a.seq < m.seq && m.seq < f.seq && a.type == "turn/input/accepted" && a.data.clientRequestId == request && m.type == "item/completed" && m.data.item.type == "agentMessage" && m.data.item.text == answer && f.type == "turn/completed" && f.data.status == "completed"
linked(e (RequestedEvent, StartedEvent, AcceptedInputEvent, MessageEvent, FinishedEvent), reviewer str, turn str, request str, prompt str, answer str) -> bool => e.0.threadId == reviewer && e.0.scope.turnId == turn && e.0.type == "client/turn/requested" && e.0.seq == 1 && e.1.threadId == reviewer && e.1.scope.turnId == turn && e.1.type == "turn/started" && e.0.seq < e.1.seq && e.1.seq < e.2.seq && issued(e.0.data, request, prompt) && tailMatches(e.2, e.3, e.4, reviewer, turn, request, answer)
observed(d DecodeOutcome((RequestedEvent, StartedEvent, AcceptedInputEvent, MessageEvent, FinishedEvent)), reviewer str, turn str, request str, prompt str, answer str) -> bool => match d { Accepted { value } => linked(value, reviewer, turn, request, prompt, answer), Rejected { path } => false }
priorLinked(e (BeforeTurn, BeginTurn, AcceptedInputEvent, MessageEvent, FinishedEvent), reviewer str, turn str, request str, prompt str, answer str) -> bool => e.0.threadId == reviewer && e.0.type == "client/turn/requested" && e.0.seq == 1 && e.1.threadId == reviewer && e.1.scope.turnId == turn && e.1.type == "turn/started" && e.0.seq < e.1.seq && e.1.seq < e.2.seq && issued(e.0.data, request, prompt) && tailMatches(e.2, e.3, e.4, reviewer, turn, request, answer)
priorObserved(d DecodeOutcome((BeforeTurn, BeginTurn, AcceptedInputEvent, MessageEvent, FinishedEvent)), reviewer str, turn str, request str, prompt str, answer str) -> bool => match d { Accepted { value } => priorLinked(value, reviewer, turn, request, prompt, answer), Rejected { path } => false }
history(raw str, reviewer str, turn str, request str, prompt str, answer str) -> bool => observed(decode(raw), reviewer, turn, request, prompt, answer) || priorObserved(decode(raw), reviewer, turn, request, prompt, answer)
subject(p str, e str, s str) -> str => p + " " + e + " " + s
```

## States

- Initial state: Owner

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
| !cut && code == 0 && has(body) | verified = origin(decode(require(body)), input.server, input.parent, input.project, input.host) | OwnerCheck |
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
| !cut && code == 0 && has(body) | verified = bound(decode(require(body)), input.reviewer, input.parent, input.project, input.host) | InspectCheck |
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
| verified | | Confirm |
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
| !cut && code == 0 && has(body) | verified = bound(decode(require(body)), input.reviewer, input.parent, input.project, input.host) | ConfirmCheck |
| else | | Unknown |

### ConfirmCheck — fork

| Condition | Actions | To |
|---|---|---|
| verified | | Done |
| else | | Unknown |

### Done — end

### Unknown — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response(answer) |
| Unknown | true | Refusal(FailCode.NoResult, "unconfirmed review") |
