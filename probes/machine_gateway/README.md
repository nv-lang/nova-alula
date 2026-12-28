# Machine gateway socket tests

Build and run the fixture from this directory.

```sh
source ~/.bb-scratch/alula-0.35.2/env.sh
nova-heavy-slot --targeted nova build --strict-effects main.nv -o /tmp/al037-machine-gateway-fixture
python3 proof.py /tmp/al037-machine-gateway-fixture -v
```

The Python suite starts the Nova fixture on a temporary loopback port and
checks routing, bearer authentication, byte framing, error responses, and
request deadlines. The fixture echoes callback inputs and supplies test
response codes.

Import `serve` from `alula.machine_gateway`. Its callback receives the literal
HTTP method, validated key, and original UTF-8 body. Create passes the
`Idempotency-Key` as its key and a nonempty body. GET and resume pass the path
key and an empty body. The callback owns JSON payload semantics and must treat
GET as read-only. It returns an HTTP status and JSON text.

The server accepts HTTP/1.0 and HTTP/1.1 on IPv4 loopback. Create requires a
positive decimal `Content-Length` and the media type `application/json` without
parameters. GET and resume accept an omitted length or zero. The server
processes one request per connection. It caps the header section at 16 KiB and
the body at 1 MiB, with independent two-second read and write deadlines. A timed-out socket
is closed.
