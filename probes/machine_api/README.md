# Publish one Alula machine as a local HTTP API

Linux, Oracle 0.1.19, Python 3. Run from a clean checkout with a built CLI.
The generator compiles the source pair in isolation, projects its types to OpenAPI
3.1 and emits a Nova entry point for the standard executor. Use a fresh output
directory. Machines requiring additional libraries or custom host primitives
are outside this profile.

```sh
cli="$PWD/target/alula"
python3 -B tools/machine_api.py --alula "$cli" \
  --machine probes/service037/gitlab.alula.md --registry probes/service037/registry.md \
  --out src/published_api
nova build src/published_api/main.nv --strict-effects --toolchain clang -o "$PWD/target/machine-host"
python3 -B probes/machine_api/proof.py "$cli" "$PWD/target/machine-host"
ALULA_TEST_CLI="$cli" python3 -B tools/test_machine_openapi.py
```

The OpenAPI document is `src/published_api/openapi.json`. Distribute it separately.
Input invariants still run inside Alula. Ambiguous top-level optional text
results are rejected during generation. The [fixture](proof.py) creates a
private directory with exact copies named machine.alula.md and registry.md,
and an operator-owned [executor.toml and grants](../service037/README.md).
Start the binary in that directory with a port and the absolute path to a
protected file containing a raw bearer token without a trailing newline.

```sh
/path/to/machine-host 8080 /private/bearer.token
```

The server listens on 127.0.0.1 and handles requests sequentially. Use a single
trusted caller domain per directory and token. Keep grants and state inaccessible
to untrusted processes. There is no public TLS listener, tenant isolation,
automatic background runner or expiry of saved keys. Do not mix CLI writers
and HTTP writers in the same directory. See [socket limits](../machine_gateway/README.md).

Each request requires Authorization with the Bearer scheme.
POST /v1/instances requires application/json and Idempotency-Key (1–64 ASCII
letters, digits, hyphens or underscores). A request body for the example is

```json
{"request":{"$variant":"GitLabRequest","name":"PipelineStatus","fields":{"project":42,"pipeline":123}}}
```

* An exact replay returns the saved observation, including after a restart.
  Changing input bytes or deployment under an existing key returns 409.
* GET /v1/instances/{key} reads the saved observation. POST /v1/instances/{key}/resume
  advances the original instance. Neither route accepts a body.
* 200 returns a finished result. 422 reports a machine refusal. 202 reports
  pending or unknown. Unknown needs independent evidence before resolving.
  After a crash before any observation is saved, GET conservatively reports unknown.
  Missing instances return 404. Invalid credentials return 401.

The test counts process invocations independently of HTTP responses. It checks
eight simultaneous submissions, exact argv, denied resources, conflicting
requests, loss of a reply, and SIGKILL after the receiver appends to disk.
The receiver is a local fixture. No live GitLab access is needed.

Run the independent recovery probe against the same CLI and generated host:

```sh
python3 -B probes/machine_api/recovery.py ../api-cli ../generated-host
```

The probe publishes operator receipts after the local receiver records a call
and loses its reply. It checks each receipt field, read-only GET with a valid
receipt available, explicit reconciliation across host restarts, and a second
host process contending for the same key. Deployment checks cover source,
registry, and executor config byte changes. The executor config is pinned per
prepared key, so a fresh key can use a valid changed config.
