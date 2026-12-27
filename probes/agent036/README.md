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
