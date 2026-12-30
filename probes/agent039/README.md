# Agent recovery: spawn, tell and stop

Recovery coverage of the generic `agent` party on the local executor. The
proof runs the CLI in separate processes against a loopback double. No
provider, credential or live service is involved.

```sh
python3 -I probes/agent039/proof.py /absolute/path/to/alula
```

The CLI needs the `resume` and `prepare` commands of 0.39. The legacy
single-request grant runs on `../baseline`; the multi-request grant section
prints `SKIP` until the CLI accepts it. Exit code 0 means every section
passed or was skipped; the first failure stops the proof with its evidence.

## Wire and keys (legacy grant, unchanged from agent036)

- Config: `agent_port`, `agent_authority` (a directory whose `agent.json`
  holds exactly `instruction` and `input`), `agent_grant_sha256`.
- `POST /agent/run` `{"key","digest","request"}` once per request of the
  instance; `GET /agent/result/<key>` for every later attempt.
- `key = sha256("<instance-id>:<request-id>")`, for example
  `sha256("i-1798592498188-3297115:agent-1")`.
- `digest = sha256` of the canonical request `{"instruction":…,"input":…}`
  taken from the pinned input: raw UTF-8, JSON escapes only where JSON needs
  them, `instruction` before `input`. The bytes of `agent.json` do not enter
  it (whitespace there changes only the config hash).
- Receipt 200 `{key,digest,answer}`; denial 403 `{key,digest,refusal:"right-withdrawn"}`.
- Codes: 0 `finished Done`, 1 `finished Failed` (stderr `alula: no_result`),
  3 `unknown <request> …` for a stopped run.
- Journal `inst.journal`: `intend`, `admit`, `done <id> lost|applied|refused
  <word>`, then `resolved <id> applied|refused NoResult agent=<key>`.

## Sections

| Section | What is proven |
|---|---|
| lost reply, lookups, restart | spawn sends one POST with the key and digest above; an empty lookup and two lost lookups leave the journal unchanged and send nothing; after a broker restart over the same receipt file one lookup resolves `resolved … agent=<key>`; replay of a finished instance asks nothing; a second instance has another key and the same digest |
| 14 wrong lookup receipts | another key, another digest, no key, no digest, an extra field, an integer or null answer, torn JSON, empty body, non-UTF-8 body, 500, 302, a 403 with another refusal text and a bare 403: each leaves the instance unknown, the journal unchanged, no POST; the next correct receipt resolves it |
| 6 wrong POST receipts | another key, non-JSON body, 500, empty body, extra field, 403 with another refusal text: the run stops with `unknown`, the receipt is on the broker, one lookup finishes, nothing is posted again |
| denial | the denial reply is lost: unknown with zero provider effects; one lookup records `resolved agent-1 refused NoResult`; replay is byte-identical; a denial that arrives needs no lookup |
| CLI killed inside the POST | the receipt is on the broker, the journal holds `intend` and `admit` only; `resume` asks once and finishes; one POST, one effect |
| broker absent | connection refused: `done agent-1 lost agent-transport`, no POST; two empty lookups; a new instance gets a new key and one POST; the stopped one stays unknown |
| independent instances | two instances in one directory: different keys, one digest; the receipt of the first offered under the key of the second is refused; resolving one does not touch the other; while one process owns an instance a second `resume` exits 1 `already owned` and asks nothing |
| two requests, stop | `chain.alula.md` asks the same request twice: the unknown first request stops the run and the second is not sent; after the lookup the second is posted once under its own key; a refused first request never lets the second out |
| grant changed | `agent.json` rewritten (whitespace, other instruction, missing field): `resume` stays unknown and does not ask the broker; the restored file resolves it |
| fidelity | quotes, backslash, newline, tab and non-BMP text in the answer reach the output exactly; a Cyrillic request has the canonical digest above; a request the grant does not name is refused before the broker (`done agent-1 refused NoResult`); an answer above the body limit stays unknown |

`broker.py` records a receipt under the key before it answers, as a broker
that owns the provider handoff would, and keeps the file across `restart()`.

## Multi-request grant

`steps.alula.md` asks `spawn`/`a`, then `tell`/`b`. The grant is
`{"version":1,"requests":[{"instruction":"spawn","input":"a"},{"instruction":"tell","input":"b"}]}`.
Once the CLI accepts it, the section pins the digest of each request to the
canonical text of that request, checks the keys `agent-1` and `agent-2`, a
lost reply on `tell`, a wrong digest on lookup and a lookup after a broker
restart. `AGENT039_VERBOSE=1` prints the observed digests.

## Limitations

- The double is trusted and local. It proves the executor's order of
  admission, send, lookup and stop, not a provider's authorization, billing
  or revocation. That evidence stays with the integrator (agent036).
- Every failed reconciliation prints `unknown <id> - no confirmed result
  for <instance>-<id>`; the reason of the lookup (`agent-authorization`,
  `agent-receipt`, transport) is not reported. An operator cannot tell a
  changed grant from a missing receipt without reading `agent.json`.
- The key carries the instance id and nothing of the directory. Two
  directories prepared with one id share the key; the second replays the
  answer of the first (`prepare --id`). `start` ids carry the time and pid.
- An answer larger than the 65536-byte body limit of the executor is a lost
  transport on both routes; the instance stays unknown. There is no range
  or chunked lookup.
- A rotated `agent.json` bars the lookup of a receipt the broker holds; the
  grant has to be restored to the pinned bytes to resolve.
- The lookup is one HTTP request: a lost reply is not retried inside a
  resume. Each retry is a separate `resume`.
- Tests cover Linux and the local executor. No network file system, torn
  disk write or `watch` is modeled here.
