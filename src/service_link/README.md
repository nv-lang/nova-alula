# service_link: the transport of the parties of the kind `сервис` (0.33, AL-161)

The engine's `Link` handler that performs the HTTP request of a party of the service and hands its answer back as an incoming event. The contract (the input and the result
types) lives in the record of the host registry (`registry.md`, the table `## Services`, three cells `id | input | result`); the transport is the data of the host's binding,
found by the same service id, never a column of the registry. The loader checks the contract, this module owns the wire.

- `HttpRoute { id, endpoint, method, headers }` — the transport of one service, built by the host from its binding data (the retry/idempotency policy is the host's and is not read here).
- `new_service_world(routes)` / `service_link(world)` — the handler of `Link`: `send` performs the request synchronously and puts the outcome into the inbox, `receive` hands it
  out, `cancel` and `ack` are remembered (the engine's mechanics own their meaning).
- The request is the typed text that the engine builds (the codec of the request), sent as the body with `Content-Type: application/json`; the answer is the response body — the
  machine reads it by its `разбор`/codec, so the link does not know the machine types.
- Outcomes: a 2xx answer is the event `answer` with the body; a non-2xx status, a malformed endpoint and a malformed response are `failure` with the code `no_result` (the product
  maps its HTTP statuses to its own codes by a library, AL-161); a connection that cannot be opened or breaks is `connection_lost`. The event carries the source key
  `svc-<request id>`, which the engine acknowledges after the commit.
- The transport is the host policy v1: plain HTTP/1.1 over `std.net` (`http://` only; TLS, redirects, proxies and byte limits are the policy of the host). The request is executed synchronously in
  `send`: a real executor with a queue over the transport is a later stage (the same boundary as the queue of acting calls, format section 7).
- The live probe (`service_link_test.nv`) runs a machine of one service party against a real HTTP server in the same process: 200, 500 and an unreachable endpoint.
