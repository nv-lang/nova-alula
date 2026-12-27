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
