# Approval callback on Linux

This example uses one private working directory per deployment. The local operator
authenticates the reviewer separately and passes the opaque token through a protected
channel. Access to the working directory is privileged. Do not give reviewers shell
access to it. Never log the issue output. There is no public token issuance endpoint.

Run from the root of a checkout containing these changes.

```sh
cli="$PWD/target/alula"
example="$PWD/probes/approval"
umask 077
work=$(mktemp -d)
cd "$work"
printf '%s\n' 'provider_review = "approval"' > executor.toml
printf '%s' '{"version":"candidate-7"}' > input.json
"$cli" prepare "$example/release.alula.md" --id release7 --registry "$example/registry.md" --config executor.toml --input input.json
"$cli" resume release7 || test "$?" = 3
token=$("$cli" callback issue release7 review-1 60000) || exit 1
printf '%s' "$token" > token
unset token
printf '%s' approve > decision
"$cli" callback deliver release7 review-1 token decision
"$cli" resume release7
```

The example keeps the raw token file for the duration of a test only. Production
hosts should limit its lifetime and remove it after acknowledgement. Both token
and decision files contain exact bytes without a newline. Acceptable decisions
are approve and reject. The duration is 1–86400000 milliseconds from issuance.
A duplicate body returns the original receipt until expiry. A changed body
conflicts. An already accepted decision survives expiry and restart.

Use `alula callback cancel release7 review-1` to revoke an outstanding token.
If token delivery failed, cancel the outstanding attempt and let the machine
decide whether to request another approval. A new request has a new ID.
Cancellation and expiry are observed on resume. This profile has no background
timer. The callback SDK supports monotonically increasing attempts when a
custom host reuses request IDs. The CLI uses attempt 1 per distinct request.

Run `python3 -B probes/approval/proof.py target/alula` for the negative controls.
The SDK lives in [src/callback](../../src/callback). The deployment boundary
with Cluster is described in [the contract proposal](../../docs/tasks/184-cluster-contract.ru.md).
