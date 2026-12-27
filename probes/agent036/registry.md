# Host registry

registry_version: 2
alula_version: 0.36
language: en

## Types

```alula
AgentCall enum
  | Ask { instruction str, input str }
AgentRequest { call AgentCall }
AgentResult enum
  | Answered { answer str }
```

## Services

| id | input | result |
|---|---|---|
| agent | AgentRequest | AgentResult |
