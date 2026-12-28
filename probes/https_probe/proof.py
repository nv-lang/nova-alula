#!/usr/bin/env python3
"""Exercise the standalone client against a TLS server outside its process."""

from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import gzip
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import time

TOKEN = "fixture-secret-only-for-this-test"
EXACT = "/api/v4/projects/42/pipelines/123/a%2Fb%20%C3%A9?q%26x=a%2Bb%20%3D%2F"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def serve(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.server.hits.append((
            self.command, self.path, self.headers.get("Host"),
            self.headers.get("Authorization") == f"Bearer {TOKEN}",
            self.headers.get("Accept-Encoding"), data,
        ))
        path = self.path
        if path == "/close":
            return
        if path == "/slow":
            time.sleep(2.5)
            return
        if path == "/bad-framing":
            self.connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: nope\r\n\r\n")
            return
        status = {"/forbidden": 403, "/missing": 404, "/redirect": 302}.get(path, 200)
        body = b'{"ok":true}'
        if path in {"/encoded", "/decoded"}:
            body = b"x" * 17
        elif path == "/malformed":
            body = b"{bad"
        elif path == "/compressed":
            body = gzip.compress(b'{"ok":true}')
        self.send_response(status)
        if path == "/redirect":
            self.send_header("Location", "/redirect-target")
        if path == "/headers":
            self.send_header("X-Large", "x" * 5000)
        if path == "/compressed":
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    do_GET = serve
    do_POST = serve


def run_proof(binary, temp, endpoint="127.0.0.1"):
    cert = str(temp / "cert.pem")
    key = str(temp / "key.pem")
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
         "-subj", "/CN=fixture.test", "-addext", "subjectAltName=DNS:fixture.test",
         "-keyout", key, "-out", cert],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    context.set_alpn_protocols(["http/1.1"])
    names = []
    context.set_servername_callback(lambda sock, name, ctx: names.append(name))
    with ThreadingHTTPServer((endpoint, 0), Handler) as server:
        server.hits = []
        server.socket = context.wrap_socket(server.socket, server_side=True)
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        port = str(server.server_port)

        def invoke(case, expected, *, host="fixture.test", peer=endpoint, roots=cert,
                   policy="private", token=TOKEN):
            environment = dict(os.environ)
            if token is not None:
                environment["ALULA_HTTPS_PROBE_TOKEN"] = token
            else:
                environment.pop("ALULA_HTTPS_PROBE_TOKEN", None)
            proc = subprocess.run(
                [binary, host, peer, port, roots, policy, case, "auth"],
                env=environment, capture_output=True, timeout=7, check=False,
            )
            assert TOKEN.encode() not in proc.stdout + proc.stderr, "credential printed"
            assert proc.returncode == 0, (case, proc.returncode, proc.stderr)
            assert proc.stdout.decode().strip() == expected, (case, expected, proc.stdout, proc.stderr)

        try:
            invoke("path", "status 200")
            for case, expected in {
                "post": "status 200",
                "forbidden": "status 403",
                "missing": "status 404",
                "redirect": "status 302",
                "malformed": "error malformed-json",
                "bad-framing": "error invalid-response",
                "encoded": "error response-limit",
                "decoded": "error response-limit",
                "headers": "error response-limit",
                "compressed": "error unsupported-encoding",
                "close": "error transport-lost",
                "slow": "error timed-out",
            }.items():
                invoke(case, expected)
            invoke("bad-cert-name", "error tls-failed", host="wrong.test")
            invoke("bad-cert-roots", "error tls-failed", roots="system")
            blocked = "127.0.0.1" if endpoint == "127.0.0.1" else "169.254.169.254"
            invoke("denied-peer", "error destination-denied", peer=blocked, policy="public")
            invoke("denied-route", "error invalid-request")
            invoke("changed-peer", "error connect-failed", peer="127.0.0.2")
            invoke("missing-token", "error credential-unavailable", token=None)
            invoke("invalid-token", "error credential-unavailable", token=TOKEN + "\r\nX-Test: risk")
            seen = Counter(path for _, path, *_ in server.hits)
            assert seen == Counter({path: 1 for path in (
                EXACT, "/post", "/forbidden", "/missing", "/redirect", "/malformed", "/bad-framing",
                "/encoded", "/decoded", "/headers", "/compressed", "/close", "/slow",
            )}), seen
            for method, path, host, authorized, encoding, data in server.hits:
                assert host == "fixture.test:" + port, "wrong Host"
                assert authorized and encoding == "identity", "wrong credential or encoding negotiation"
                assert (method, data) == (("POST", b'{"value":42}') if path == "/post" else ("GET", b""))
            assert Counter(names) == Counter({"fixture.test": 14, "wrong.test": 1}), names
            print(f"HTTPS proof passed on {endpoint}: 13 HTTP requests; exact method, host and target")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="alula-https-probe-") as directory:
        run_proof(str(Path(sys.argv[1]).resolve()), Path(directory), *sys.argv[2:])
