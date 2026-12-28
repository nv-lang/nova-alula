"""Probe durable GitLabStand recovery on Linux: python3 crash.py PATH_TO_ALULA."""
import argparse
from contextlib import ExitStack, closing, contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import sqlite3
import ssl
import subprocess
import tempfile
import threading

HERE = Path(__file__).resolve().parent
ADAPTER = HERE.parents[1] / "src/service_adapters/gitlab.nv"
OPERATION = "create-issue"
ISSUES = "/api/v4/projects/42/issues"
TITLE = "crash probe"
TOKEN = "fixture-crash-token"
TIMEOUT = 30


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.receive()

    def do_GET(self):
        self.receive()

    def receive(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        server = self.server
        accepted = (
            self.command == "POST"
            and self.path == ISSUES
            and self.headers.get("Authorization") == f"Bearer {TOKEN}"
            and body == server.expected_body
        )
        with closing(sqlite3.connect(server.ledger)) as db, db:
            db.execute("INSERT INTO requests VALUES (?, ?)", (self.command, self.path))
            if accepted:
                # The receiver creates a new issue for every valid delivery.
                db.execute("INSERT INTO issues (title) VALUES (?)", (TITLE,))

        if accepted:
            server.accepted.set()
            # Hold the connection open with no status line or response headers.
            server.release.wait(TIMEOUT)
            self.close_connection = True
        else:
            self.send_error(404)


@contextmanager
def fixture(root, receiver=Receiver):
    cert, key = root / "cert.pem", root / "key.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=fixture.test", "-addext", "subjectAltName=DNS:fixture.test",
         "-keyout", key, "-out", cert],
        check=True, capture_output=True, timeout=TIMEOUT,
    )
    ledger = root / "receiver.sqlite"
    with closing(sqlite3.connect(ledger)) as db, db:
        db.execute("CREATE TABLE requests (method TEXT, path TEXT)")
        db.execute("CREATE TABLE issues (iid INTEGER PRIMARY KEY, title TEXT)")
    with ThreadingHTTPServer(("127.0.0.1", 0), receiver) as server:
        server.ledger = ledger
        server.expected_body = json.dumps({"title": TITLE}, separators=(",", ":")).encode()
        server.accepted = threading.Event()
        server.release = threading.Event()
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            yield server, cert.read_bytes()
        finally:
            server.release.set()
            server.shutdown()
            worker.join()


def counts(server):
    with closing(sqlite3.connect(server.ledger)) as db:
        sends = db.execute("SELECT COUNT(*) FROM requests WHERE method = 'POST'").fetchone()[0]
        lookups = db.execute("SELECT COUNT(*) FROM requests WHERE method = 'GET'").fetchone()[0]
        effects = db.execute("SELECT COUNT(*) FROM issues").fetchone()[0]
    return sends, lookups, effects


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


class Instance:
    def __init__(self, cli, cwd, server, ca):
        self.cli = cli
        self.cwd = cwd
        mount = cwd / "operator"
        route = mount / OPERATION
        route.mkdir(parents=True)
        (route / "reader.token").write_text(TOKEN, encoding="utf-8")
        ca_file = route / "ca.pem"
        ca_file.write_bytes(ca)
        self.grant = route / "grant.json"
        write_json(self.grant, dict(
            route_id=OPERATION, method="POST", host="fixture.test", port=server.server_port,
            peer_ip="127.0.0.1", allow_private=True, ca_sha256=digest(ca_file),
            credential_ref="reader",
        ))
        self.binding = mount / "binding.json"
        write_json(self.binding, dict(
            adapter_id="gitlab-stand", adapter_version="1", adapter_digest=digest(ADAPTER),
            operations=[
                dict(operation_id=name, route_id=name, transport="http",
                     resources=["42"] if name == OPERATION else [],
                     transport_identity=digest(self.grant))
                for name in ("pipeline-status", OPERATION, "close-issue")
            ],
        ))
        (cwd / "executor.toml").write_text(
            "service_gitlab = " + json.dumps([str(mount), digest(self.binding)]) + "\n",
            encoding="utf-8",
        )
        write_json(cwd / "input.json", {"request": {
            "$variant": "GitLabRequest", "name": "CreateIssue",
            "fields": {"project": 42, "title": TITLE},
        }})
        prepared = subprocess.run(
            [cli, "prepare", HERE / "gitlab.alula.md", "--id", "sample",
             "--registry", HERE / "registry.md", "--config", "executor.toml",
             "--input", "input.json"],
            cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT,
        )
        assert prepared.returncode == 0, prepared

    @contextmanager
    def resume(self, gate=subprocess.DEVNULL):
        args = [self.cli, "resume", "sample"]
        if gate != subprocess.DEVNULL:
            # Both launchers wait for EOF and then exec the real CLI.
            args = ["/bin/sh", "-c", 'read -r unused; exec "$@"', "resume-gate", *args]
        with subprocess.Popen(
            args, cwd=self.cwd, stdin=gate, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True,
        ) as process:
            try:
                yield process
            finally:
                if process.poll() is None:
                    process.kill()

    def run(self):
        with self.resume() as process:
            return outcome(process)


def outcome(process):
    output, _ = process.communicate(timeout=TIMEOUT)
    return process.returncode, output


def unknown(result):
    code, output = result
    return code == 3 and any(line.startswith("unknown ") for line in output.splitlines())


def concurrent_resumes(instance):
    with ExitStack() as stack:
        reader, writer = os.pipe()
        gate = stack.enter_context(os.fdopen(reader, "rb"))
        release = stack.enter_context(os.fdopen(writer, "wb"))
        first = stack.enter_context(instance.resume(gate))
        second = stack.enter_context(instance.resume(gate))
        release.close()
        return [outcome(first), outcome(second)]


def probe(cli, root, server, ca):
    killed = Instance(cli, root / "killed", server, ca)
    assert counts(server) == (0, 0, 0)
    with killed.resume() as process:
        assert server.accepted.wait(5), "TLS fixture did not accept a create before the deadline"
        assert not server.release.is_set()
        assert process.poll() is None, "CLI exited while the receiver held the response"
        assert counts(server) == (1, 0, 1)
        process.kill()
        result = outcome(process)
        assert result[0] == -signal.SIGKILL, result
    server.release.set()

    resumes = concurrent_resumes(killed)
    assert any(unknown(result) for result in resumes), resumes
    assert all(
        unknown(result) or (result[0] == 1 and "instance unavailable or already owned" in result[1])
        for result in resumes
    ), resumes
    result = killed.run()
    assert unknown(result), result
    assert counts(server) == (1, 0, 1)
    print(f"PASS killed after acceptance before response, concurrent resume exit codes "
          f"{[code for code, _ in resumes]}, later resume Unknown")

    changed_binding = Instance(cli, root / "changed-binding", server, ca)
    binding = json.loads(changed_binding.binding.read_text(encoding="utf-8"))
    binding["operations"][1]["resources"].append("43")
    write_json(changed_binding.binding, binding)
    result = changed_binding.run()
    assert result[0] == 1 and "service binding changed" in result[1], result
    assert counts(server) == (1, 0, 1)
    print("PASS changed binding denied before sending")

    changed_grant = Instance(cli, root / "changed-grant", server, ca)
    grant = json.loads(changed_grant.grant.read_text(encoding="utf-8"))
    # Empty credential_ref is valid and keeps the original peer and route reachable.
    grant["credential_ref"] = ""
    write_json(changed_grant.grant, grant)
    result = changed_grant.run()
    assert result[0] == 1 and "finished Failed" in result[1], result
    assert counts(server) == (1, 0, 1)
    print("PASS changed grant denied before sending")
    print("Receiver counts: POST sends=1, GET lookups=0, committed issues=1")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    cli = parser.parse_args().cli.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="alula037-crash-") as work:
        root = Path(work)
        with fixture(root) as (server, ca):
            probe(cli, root, server, ca)


if __name__ == "__main__":
    main()
