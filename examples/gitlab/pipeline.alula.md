# Machine: Pipeline

- machine: Pipeline
- revision: 1
- alula_version: 0.38
- language: en

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|---|
| gitlab | gitlab | service | — | — | — | — | attempts |

## States

- Initial state: CheckPipeline

### CheckPipeline — appeal
- Party: gitlab
- Request: GitLabRequest.PipelineStatus { project: 42, pipeline: 123 }

| Event | Condition | Actions | To |
|---|---|---|---|
| response |  |  | Done |
| failure(code) |  |  | Failed |

### Done — end

### Failed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Done | true | Response("done") |
| Failed | true | Refusal(FailCode.NoResult, "service failure") |
