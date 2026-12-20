# Explicit local service

The branch proposal machine uses the same service contract for a local handler
and for an HTTP binding. Its conflict row receives a typed outcome. It models
publication as a fixture and performs no repository operation.

The [local adapter tests](../../src/service_local/local_test.nv) provide the
handler implementation used for this example. The test simulates a foreign
branch and a successful creation whose response was lost. The latter is
reconciled using the same stable effect key.

From the package root, run:

```sh
alula check probes/local-service/branch.alula.md --registry probes/local-service/registry.md
alula test probes/local-service
nova test src/service_local
```

Use the embedding host API described in the
[local binding contract](../../docs/norms/local-service-binding.md) for dispatch.
