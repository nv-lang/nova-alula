# The HTTP provider of the executor: the proof on a real transport

[Design](../../docs/alula-036.md) · [Проект](../../docs/alula-036.ru.md)

From the repository root with the SDK of Oracle 0.1.19 on `PATH`:

    (cd probes/http_probe && nova build main.nv -o "$PWD/../../target/http_probe")
    bash probes/http_probe/proof.sh target/http_probe

The provider of main.nv makes one GET to a named route of one allowed origin through the `http` package and answers the way the design asks (section 3, "HTTP": an HTTP status and a lost reply are not one thing):

| What came | The answer |
|---|---|
| a status, 2xx | `applied <body>` when the body is one word |
| a status, anything else | `refused status=<code>` — the provider answered, and the answer is a refusal; a redirect is a status too and is not followed |
| no status | `lost <kind>`: the connection did not open, was closed before the answer, timed out, the origin is not allowed, the body was over the bound |

The policy of the client: the origin is in an allow-list, redirects are not followed, the body is bounded (64 KiB), the whole exchange is bounded in time (3 s to connect, 5 s in all).

| Case | What is shown |
|---|---|
| 1 | a 2xx with a body of one word is the answer |
| 2 | 502, 404 and a 302 are refusals that name the status; the target of the redirect is not asked |
| 3 | no status is a loss: closed without an answer, no answer in time (the bound of the client, not the 8 s of the server), an origin that is not allowed |
| 4 | a body of two words, or over the bound, is not taken for the answer |
| 5 | the server saw every request of the proof once: no retries behind the back of the admission |

The server is `server.py`, a local stand-in for CI that counts its requests. With a third argument it also serves the routes of a build check (`/build/<rev>`, `/status/<n>`) for the ci provider over HTTP of [the executor probe](../executor_probe/README.md).

## The version of `http`

The probe uses the pin of the root: `http` `0.4.1` with `tls` `0.4.0` and `compress` `0.3.0` (owner decision of 2026-12-26: the newest versions). Before it the root held `http` `>=0.3.0, <0.4.0` (lock `0.3.7`) and `compress` `0.2.1`, and none of that built with Oracle 0.1.19: `http` 0.3.0 fails in `transport/real.nv`, 0.3.2–0.3.7 in `client/client.nv` (`E_IMPLICIT_NARROWING` at `remaining_ms`) and in `body.nv` (`D133-not-consumed`); `compress` 0.2.1 fails on the old `#cfg` notation. Nothing in `src/` imports `http`, so the suites never met it — this probe did.
