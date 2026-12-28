"""Run GitLabStand with a disposable HTTPS endpoint and count effects independently."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import ssl
import subprocess
import tempfile
import threading
from proof import check


class Endpoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def serve(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        server = self.server
        server.sent += 1
        assert self.headers["Authorization"] == "Bearer " + server.token
        if self.command == "POST":
            assert self.path == "/api/v4/projects/42/issues"
            assert json.loads(body) == {"title": "demo"}
            server.created += 1
            if server.drop:
                self.close_connection = True
                return
            data = dict(iid=457, project_id=42, title="demo")
        else:
            assert self.path == "/api/v4/projects/42/pipelines/123"
            data = dict(project_id=42, id=123, status="success")
        raw = json.dumps(data).encode()
        self.send_response(201 if self.command == "POST" else 200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_GET = serve
    do_POST = serve


with tempfile.TemporaryDirectory() as work, ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
    cert, key = Path(work) / "cert.pem", Path(work) / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=fixture.test", "-addext", "subjectAltName=DNS:fixture.test",
                    "-keyout", key, "-out", cert], check=True, stderr=subprocess.DEVNULL)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.token = "ephemeral-test-value"
    server.pem = cert.read_bytes()
    server.sent = server.created = 0
    server.drop = False
    worker = threading.Thread(target=server.serve_forever)
    worker.start()
    try:
        check("http", server=server, revoke=True)
        assert server.sent == 0
        check("http", server=server)
        assert server.sent == 1
        check("http", server=server, create=True)
        assert (server.sent, server.created) == (2, 1)
        server.drop = True
        check("http", server=server, create=True, lost=True)
        assert (server.sent, server.created) == (3, 2)
        print("PASS lost response after create, one write despite repeat resume")
    finally:
        server.shutdown()
        worker.join()
