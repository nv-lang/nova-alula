# Explicit local service

The branch proposal machine uses the same service contract for a local handler
and for an HTTP binding. Its conflict row receives a typed outcome. It models
publication as a fixture and performs no repository operation.

The [local adapter tests](../../src/service_local/local_test.nv) provide the
handler implementation used for this example. An occupied branch returns
`Conflict`. After a lost response, the handler looks up the original effect key
and compares the current branch tip with the SHA in the original request.
A changed tip leaves the outcome unknown. The handler neither overwrites the
branch nor retries creation. Changing the requested SHA also changes the
fingerprint, so the original receipt cannot authorize that lookup.

From the package root, run:

```sh
alula check probes/local-service/branch.alula.md --registry probes/local-service/registry.md
alula test probes/local-service
nova test src/service_local
```

Use the embedding host API described in the
[local binding contract](../../docs/norms/local-service-binding.md) for dispatch.
