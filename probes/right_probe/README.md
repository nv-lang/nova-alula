# Last permission check at the transport boundary

This Linux experiment uses the durable owner lock shared by two instance
processes and the process that revokes a grant. Give each right its own
trusted owner directory. The request carries the generation pinned before
admission. The owner provisions that generation once and must never reuse it.
Only a durable replacement confirms withdrawal. A busy owner has made no
decision. Missing or malformed grant data prevents issuance.

Run from the root with the Oracle environment active.

```sh
(cd probes/right_probe && nova build main.nv -o "$PWD/../../target/right_probe")
python3 probes/right_probe/proof.py target/right_probe
```

The driver passes a connected **nonblocking** loopback TCP descriptor to
the probe. No secret is read and the peer sends no reply. A connection alone
carries no request. The critical section covers the final generation check
and one nonblocking write. The first byte accepted by the kernel starts the
operation. A short write or error yields an unknown outcome without retry.

The driver stops the issuing process at three barriers.

* Before the check, revocation wins. Neither A nor B sends bytes.
* After the check, while the lock is held, B and revocation both report busy.
  A sends exactly one request. The owner then revokes and B is denied.
* After handoff and release, while A still holds the connected socket and
  has no reply, withdrawal succeeds. B is denied. A's request remains issued.

This proves only the local handoff on a prepared socket. The production HTTP
adapter needs an equivalent hook inside the transport. Wrapping a blocking
`RequestBuilder.send()` would hold the lock through the response.
Unmanaged file replacement, TLS, creation of a connection and remote
cancellation are outside this experiment.
