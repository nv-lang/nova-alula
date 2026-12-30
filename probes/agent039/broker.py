"""Loopback broker double with receipts that survive a broker restart.

The double is trusted only inside the proof. It records one receipt per key
before it answers, as a broker that owns the provider handoff would. It never
calls a provider and carries no credentials. The proof scripts the answer of
each route through `post_mode` and `get_mode`; `restart()` closes the server
and opens another one on the same port over the same receipt file.
"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import socket
import threading

DROP = object()


class Broker:
    def __init__(self, store):
        self.store = Path(store)
        self.receipts = json.loads(self.store.read_text()) if self.store.exists() else {}
        self.posts, self.gets = [], []
        self.effects = 0
        self.post_mode = "ok"
        self.get_mode = "ok"
        self.answer = "verified"
        self.generation = 0
        self.lock = threading.Lock()
        self.server = None
        self.thread = None
        self.port = None

    def start(self):
        self.server = HTTPServer(("127.0.0.1", self.port or 0), self.handler())
        self.port = self.server.server_port
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.generation += 1

    def restart(self):
        self.stop()
        self.receipts = json.loads(self.store.read_text())
        self.start()

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)
            self.server = None

    def handler(self):
        broker = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def reply(self, status, value, raw=None):
                body = raw if raw is not None else json.dumps(value).encode()
                self.send_response(status)
                if raw is None:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    self.close_connection = True

            def drop(self):
                self.connection.shutdown(socket.SHUT_RDWR)
                self.close_connection = True

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                req = json.loads(self.rfile.read(length))
                with broker.lock:
                    broker.posts.append(req)
                    key, digest = req["key"], req["digest"]
                    stored = broker.receipts.get(key)
                    if stored is not None and stored["digest"] != digest:
                        self.reply(409, {})
                        return
                    mode = broker.post_mode
                    if stored is None and mode not in ("denied", "denied_reply"):
                        broker.receipts[key] = dict(key=key, digest=digest, answer=broker.answer)
                        broker.store.write_text(json.dumps(broker.receipts))
                        broker.effects += 1
                    if stored is None and mode in ("denied", "denied_reply"):
                        broker.receipts[key] = dict(key=key, digest=digest, refusal="right-withdrawn")
                        broker.store.write_text(json.dumps(broker.receipts))
                if mode == "hang":
                    import time
                    time.sleep(4)
                    self.reply(200, broker.receipts[key])
                elif (mode == "drop" or (mode == "drop_first" and len(broker.posts) == 1)
                      or (mode == "drop_tell" and req["request"]["instruction"] == "tell")):
                    self.drop()
                elif mode == "down":
                    self.drop()
                elif mode == "denied":
                    self.drop()
                elif mode == "denied_reply":
                    self.reply(403, broker.receipts[key])  # stored as a refusal above
                elif mode == "wrong_key":
                    self.reply(200, dict(stored or broker.receipts[key], key="another-request"))
                elif mode == "garbage":
                    self.reply(200, b"<html>ok</html>", b"<html>ok</html>")
                elif mode == "http500":
                    self.reply(500, {})
                elif mode == "empty":
                    self.reply(200, b"", b"")
                elif mode == "extra":
                    self.reply(200, dict(broker.receipts[key], charge="none"))
                elif mode == "denied_other":
                    self.reply(403, dict(key=key, digest=digest, refusal="provider-down"))
                elif mode == "big":
                    self.reply(200, dict(key=key, digest=digest, answer="x" * 70000))
                else:
                    self.reply(200, broker.receipts[key])

            def do_GET(self):
                key = self.path.removeprefix("/agent/result/")
                assert self.path.startswith("/agent/result/") and "\n" not in key
                with broker.lock:
                    broker.gets.append(key)
                    mode, receipt = broker.get_mode, broker.receipts.get(key)
                if mode == "drop" or receipt is None and mode == "hang":
                    self.drop()
                elif mode == "hang":
                    import time
                    time.sleep(4)
                    self.reply(404, {})
                elif mode == "miss" or receipt is None:
                    self.reply(404, {})
                elif mode == "http500":
                    self.reply(500, {})
                elif mode == "redirect":
                    self.reply(302, {}, b"")
                elif mode == "wrong_key":
                    self.reply(200, dict(receipt, key="another-request"))
                elif mode == "wrong_digest":
                    self.reply(200, dict(receipt, digest="another-body"))
                elif mode == "cross":
                    other = [r for k, r in broker.receipts.items() if k != key][0]
                    self.reply(200, other)
                elif mode == "no_key":
                    self.reply(200, dict(digest=receipt["digest"], answer=receipt["answer"]))
                elif mode == "no_digest":
                    self.reply(200, dict(key=receipt["key"], answer=receipt["answer"]))
                elif mode == "extra":
                    self.reply(200, dict(receipt, charge="none"))
                elif mode == "answer_int":
                    self.reply(200, dict(receipt, answer=7))
                elif mode == "answer_null":
                    self.reply(200, dict(receipt, answer=None))
                elif mode == "bad_json":
                    self.reply(200, b"{", b"{")
                elif mode == "empty":
                    self.reply(200, b"", b"")
                elif mode == "non_utf8":
                    self.reply(200, b"\xff\xfe\x00\x01", b"\xff\xfe\x00\x01")
                elif mode == "denied_other":
                    self.reply(403, dict(key=key, digest=receipt["digest"], refusal="provider-down"))
                elif mode == "denied_bare":
                    self.reply(403, {})
                else:
                    status = 403 if "refusal" in receipt else 200
                    self.reply(status, receipt)

        return Handler
