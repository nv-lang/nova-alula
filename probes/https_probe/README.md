# Direct HTTPS executor probe

Run from the repository root with Oracle 0.1.19, Python 3 and OpenSSL.

```sh
source ~/.bb-scratch/alula-0.35.2/env.sh
export PATH="$HOME/.local/bin:$PATH"
mkdir -p target
nova-heavy-slot --targeted nova test src/service_https --jobs 2
nova-heavy-slot --targeted nova build probes/https_probe/main.nv -o "$PWD/target/https_probe"
python3 probes/https_probe/proof.py target/https_probe
```

The Python fixture generates a temporary certificate and accepts connections in a separate process. Give the fixture a local, non-loopback IPv4 address as its second argument to repeat the suite on that interface. Each run checks the exact encoded path and query, method, Host, SNI, bearer authentication, POST body, statuses 200/403/404/302, malformed JSON and framing, separate header and body limits, connection closure, total timeout, trust and hostname failures, and destination or credential denial. The fixture checks the request and handshake counts. Probe output contains status or a fixed error category.

An optional anonymous smoke test uses a public endpoint and the system roots. Resolve the name outside the executor and review the IPv4 result before passing it as the route pin.

```sh
getent ahostsv4 api.github.com
target/https_probe api.github.com APPROVED_IPV4 443 system public rate_limit anonymous
```

During development, the fixture passed on loopback and a non-loopback private interface. The live public request returned 200. Journal and durable recovery behavior belong to the embedding executor.

## Integration and dependency limits

- The caller authorizes the operation and resource, obtains the durable claim, and passes the trusted route and the adapter's unescaped data. The executor checks the route ID before resolving its optional credential reference. Supply a bounded credential resolver. Credential lookup elapsed time counts toward the overall network deadline.
- The route pins canonical IPv4, port, and an independent DNS name for SNI, certificate verification, and the HTTP Host field. The transport performs no DNS lookup. Update the operator configuration to authorize a new address. Private and special-purpose ranges require the explicit route opt-in.
- The existing lock pins nova-http 0.5.2 at `7f268fc3ca2f83b1baf0075dd00f81ef65a218dc`. Its standard transport resolves and dials internally without an address filter. The executor uses its request serializer, response parser, and incremental byte framer with a single-hop transport over nova-tls 0.5.0 at `f788b2623e3768b54bfd71bdccf2ced44c875cc8`. The client declares Proc. The pinned HTTPS transport installs a local handler that refuses process operations.
- The transport negotiates HTTP/1.1 and requests identity content encoding. It rejects compressed responses, so encoded framing bytes and the decoded identity body both have bounds and no decompression worker is needed. It returns statuses including redirects to the caller and performs no follow-up request.
- Adapter-provided arbitrary headers are outside the transport interface. The executor sets its own framing and encoding headers and optionally supplies a bearer token. Responses contain status and body bytes for the adapter to validate. Preserve potentially confidential response bytes in the embedding host's protected storage.
