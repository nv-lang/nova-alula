# Host registry

registry_version: 2
alula_version: 0.33
language: en

## Types

```alula
type Finding { severity Severity, evidence str, repeat bool, question bool }
type Summary { critical int>=0, probes int>=0 }
type AgentProfile { family str, model str, effort ?str }
type AgentModel { id str, provider str, variant ?str }
type TokenUsage { input ?int, output ?int, reasoning ?int, cache_read ?int, cache_write ?int }
type Usage { session str, result str, family str, model AgentModel, tokens TokenUsage, cost ?f64, created int, updated int, context_used ?int, trace str, step int }
type AgentReply { text ?str, artifact ?str, usage Usage, request_started ?int }
type Claim { kind str, statement str, source str, excerpt ?str, check Check }
type LensResult { findings []Finding, probes int>=0 }
type JournalEvent { code str, params [](str, str) }
type Severity enum
    | Critical
    | Significant
    | Desirable
type Check enum
    | Confirmed
    | ChannelDistortion
    | NotConfirmed
type ReplyCheck enum
    | Valid
    | Violated
    | Empty
type WitnessAnswer enum
    | Answered { claim Claim }
    | NotMeasured { claim str }
type EditResult enum
    | Done { proposal str }
    | Question { proposal str, question str }
type RoleContext enum
    | WitnessContext { author_question ?str, findings ?[]Finding, proposal str }
    | LensContext { proposal str, witness_answers ?[]WitnessAnswer }
    | FixContext { proposal str, gate3_findings []Finding, author_guidance ?str }
    | QuestionContext { author_question str, proposal str, gate3_findings []Finding, human_answer str }
```

## Tools

```alula
party_profile(party str) volatile -> AgentProfile
role_context(context RoleContext) volatile -> str
call_trace() volatile -> str
call_step() volatile -> int>=0
parse_witness_reply(reply AgentReply) volatile -> []WitnessAnswer
parse_author_reply(reply AgentReply) volatile -> EditResult
parse_lens_reply(reply AgentReply) volatile -> LensResult
proposal_read() volatile -> bool
proposal_with_fingerprint() volatile -> str
proposal_changed_since_attempt() volatile -> bool
count_in_model_tally(finding Finding) acting -> nothing
journal_findings(findings []Finding) acting -> nothing
journal_machine_data() acting -> nothing
journal_decision(decision str, source str, passes int>=0, open []Finding) acting -> nothing
remove_unsound(number int>=0) acting -> nothing
build_summary(number int>=0) acting -> ?Summary
close_for_writing(object str) acting -> nothing
open_for_writing(object str) acting -> nothing
move_to_archive(number int>=0, suffix int>=0) acting -> nothing
reply_validation() volatile -> ReplyCheck
close_agent_turn() acting -> nothing
check_cache(dialog_kind "main" | "delivery") acting -> nothing
```

## Tool metadata

| name | reads | writes |
|---|---|---|
| party_profile | project setting: role profiles | — |
| role_context | project objects | — |
| call_trace | envelope of the call | — |
| call_step | envelope of the call | — |
| parse_witness_reply | object: artifact file of the reply; object: proposal | — |
| parse_author_reply | object: artifact file of the reply | — |
| parse_lens_reply | object: artifact file of the reply | — |
| proposal_read | object: proposal | — |
| proposal_with_fingerprint | object: proposal | — |
| proposal_changed_since_attempt | object: proposal | — |
| count_in_model_tally | — | buffer: model tally |
| journal_findings | — | — |
| journal_machine_data | all_data | — |
| journal_decision | — | — |
| remove_unsound | lens_findings | lens_findings |
| build_summary | lens_findings; lenses | object: summary file |
| close_for_writing | — | — |
| open_for_writing | — | — |
| move_to_archive | — | — |
| reply_validation | reply_text; reply_artifact; agent_request; objects: session files | service record: form remarks (read by the turn fix) |
| close_agent_turn | — | — |
| check_cache | — | service record: request start mark |
