"""Loopback broker proof. No external API or credentials."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import socket
import runpy
import subprocess
import sys
import tempfile
from threading import Thread

cli = Path(sys.argv[1]).resolve(strict=True)
fixture = Path(__file__).resolve().parent
gate = runpy.run_path(str(fixture / "broker_gate.py"))
receipts = {}
effects = []
posts = []
lookups = []
available = False
wrong_key = True
wrong_digest = True
immediate = False
revoke_at_handoff = False
lose_denial_reply = False


class Broker(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send_json(self, status, value):
        raw = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        assert self.path == "/agent/run"
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert req["request"] == dict(instruction="echo", input="sample")
        posts.append(req["key"])
        key, digest = req["key"], req["digest"]
        def launch():
            effects.append(key)
            return "launched"
        def revoke_if_requested():
            if revoke_at_handoff:
                gate["change_right"](broker_db, False)
        result, answer = gate["dispatch"](broker_db, key, digest, launch, lambda _: "verified", revoke_if_requested)
        if result == "refused":
            receipts[key] = dict(key=key, digest=digest, refusal="right-withdrawn")
            if lose_denial_reply:
                self.connection.shutdown(socket.SHUT_RDWR)
            else:
                self.send_json(403, receipts[key])
            return
        assert result == "applied"
        receipts[key] = dict(key=key, digest=digest, answer=answer)
        if immediate:
            self.send_json(200, receipts[key])
        else:
            self.connection.shutdown(socket.SHUT_RDWR)

    def do_GET(self):
        key = self.path.removeprefix("/agent/result/")
        lookups.append(key)
        if not available or key not in receipts:
            self.send_json(404, {})
        elif wrong_key:
            self.send_json(200, dict(receipts[key], key="another-request"))
        elif wrong_digest:
            self.send_json(200, dict(receipts[key], digest="another-body"))
        else:
            self.send_json(403 if "refusal" in receipts[key] else 200, receipts[key])


with tempfile.TemporaryDirectory() as tmp, HTTPServer(("127.0.0.1", 0), Broker) as broker:
    thread = Thread(target=broker.serve_forever)
    thread.start()
    try:
        root = Path(tmp)
        broker_db = root / "broker.sqlite"
        gate["initialize"](broker_db)
        grant = json.dumps(dict(instruction="echo", input="sample"))
        (root / "agent.json").write_text(grant, encoding="utf-8")
        (root / "cfg").write_text(f'agent_port = {broker.server_port}\n'
                                  f'agent_authority = "{root.as_posix()}"\n'
                                  f'agent_grant_sha256 = "{sha256(grant.encode()).hexdigest()}"\n')
        (root / "input").write_text("{}")
        start = ["start", fixture / "agent.alula.md", "--registry", fixture / "registry.md",
                 "--config", "cfg", "--input", "input"]

        def call(argv, expected):
            p = subprocess.run([cli, *argv], cwd=root, capture_output=True, timeout=12)
            if p.returncode != expected:
                raise RuntimeError((p.returncode, p.stdout, p.stderr))
            return p.stdout

        out = call(start, 3)
        assert b"unknown agent-1" in out and len(posts) == 1, out
        resume = ["resume", out.splitlines()[0].split()[1].decode()]
        call(resume, 3)
        available = True
        call(resume, 3)
        wrong_key = False
        call(resume, 3)
        wrong_digest = False
        out = call(resume, 0)
        assert out.endswith(b"verified\n"), out
        assert call(resume, 0) == out
        assert posts == [lookups[0]] and len(lookups) == 4 and set(lookups) == set(posts)

        immediate = True
        out = call(start, 0)
        resume = ["resume", out.splitlines()[0].split()[1].decode()]
        assert out.endswith(b"verified\n") and call(resume, 0) == out
        assert len(posts) == 2 and len(lookups) == 4
        revoke_at_handoff = True
        lose_denial_reply = True
        denied = call(start, 3)
        assert len(posts) == 3 and len(effects) == 2
        resume = ["resume", denied.splitlines()[0].split()[1].decode()]
        call(resume, 1)
        call(resume, 1)
        assert len(posts) == 3 and len(effects) == 2 and len(lookups) == 5
        (root / "agent.json").write_text(grant + "\n")
        call(start, 1)
        assert len(posts) == 3 and len(lookups) == 5
        print("PASS lost reply, mismatched key and digest, direct replay, revoked grant and lost refusal")
    finally:
        broker.shutdown()
        thread.join(timeout=5)
