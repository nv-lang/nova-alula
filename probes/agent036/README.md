# Agent loopback binding

Build the standard native CLI with the pinned SDK and run:

    python3 -I probes/agent036/proof.py target/alula

The operator selects the loopback agent_port, a private agent_authority,
and agent_grant_sha256. In that directory agent.json contains exactly
instruction and input. The machine uses the typed AgentCall.Ask and
AgentResult.Answered contract. Its exact instruction and input must
match the pinned grant. No remote URL or credentials are passed in the
machine request.

The broker receives POST /agent/run with a key, a request digest, and the
request. The executor permits the send only once, then checks the key and
digest in the 200 receipt before making the answer available to the
machine. When a receipt is missing, malformed, or has another key or
digest, recovery uses GET /agent/result/<key>. This route must look up a
receipt without executing the agent or incurring a charge. An empty
lookup does not authorize submission. A completed instance replays the
recorded result.

The broker is trusted and must enforce its own authorization at provider
handoff, including revocation and mapping from key to request. An
operator grant check in the CLI does not serialize revocation at a remote
provider. The proof uses a local double, including refusal of a changed
grant before a new POST. It does not certify external credentials,
provider billing, or real-provider revocation.

## Broker authorization and restart proof

Run `python3 -B probes/agent036/broker_gate_test.py` on a disposable host.
broker_gate.py models the local broker boundary with a private SQLite
database. It persists a pending admission before dispatch. The authority
transaction checks the epoch and serializes the final local launch with
revocation. The transaction ends before waiting for a provider result.
A revocation followed by a regrant changes the epoch and cannot revive
an earlier pending permit. The test uses a real child and an abrupt
broker exit after the child effect. Restoring the database leaves the
request pending and refuses another launch.

A definitive no-handoff refusal can be returned as HTTP 403 with exactly
key, digest, and refusal set to right-withdrawn. The CLI trusts this
receipt only for the matching key and digest. An arbitrary HTTP 403
remains unknown. The loopback test loses the refusal response, then
retrieves it without another POST or provider invocation.

For an actual provider, the integrator must supply a trusted launch
boundary and a verifier for its durable receipts. The reference gate
and test child do not contact an external agent.

The same offline test gives the crash child a provider-owned receipt
fixture. The child flushes the effect marker and receipt before the
broker exits. After reopening the broker database, the test still sees
pending and forbids another launch. A separate read-only lookup checks
the fixture receipt for the original key, digest and model, with a
response ID and a charge ID. It rejects missing or mismatched evidence
and reads the matching receipt twice while the effect count stays fixed.
The fixture uses local files and tests process exit. Its IDs model
provider evidence and carry no authority outside the test.

## Minimum provider evidence for paid acceptance

- Identify the provider and model, the authorized account and budget,
  and the last authorization check serialized with provider handoff.
  Bind the stable operation key and exact instruction, input and model
  fingerprint to the provider request ID across broker restart.
- Provide durable evidence of handoff and a verified result tied to
  that request ID, including the provider response ID. Provide a
  billing record that can be correlated with the same operation.
- Provide a lookup by the original operation's provider identity
  that neither executes nor charges. After a lost reply and broker
  restart, demonstrate one handoff, the matching durable result, and
  one billing record, with no additional handoff or charge on lookup
  or replay. Missing or unverifiable evidence leaves the operation
  unknown and bars resubmission. Demonstrate that withdrawal before
  handoff leaves the provider call and charge counts at zero.

The trusted broker checks this evidence before projecting it into the
CLI's key, digest and answer receipt. The Canopus integrator
(`thr_wu78b7zkri`) has yet to confirm a provider with both lookup and
a correlated billing record. Paid acceptance remains blocked on that
confirmation and a separately authorized run.
