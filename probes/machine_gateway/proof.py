"""Exercise the Nova gateway through real IPv4 loopback sockets."""
import http.client
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest


BINARY = Path(sys.argv.pop(1)).resolve(strict=True)
TOKEN = "fixture-secret"
AUTH = ("Authorization", f"Bearer {TOKEN}")
BASE = "/v1/instances"


def wire(method, path, *headers, body=b"", auth=True):
    fields = [("Host", "localhost")]
    if auth:
        fields.append(AUTH)
    fields.extend(headers)
    return (
        f"{method} {path} HTTP/1.1\r\n"
        + "".join(f"{name}: {value}\r\n" for name, value in fields)
        + "\r\n"
    ).encode() + body


def create(body, **kwargs):
    return wire(
        "POST", BASE, ("Idempotency-Key", "New_1"),
        ("Content-Type", "application/json"), ("Content-Length", str(len(body))),
        body=body, **kwargs,
    )


class Gateway(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            cls.port = reservation.getsockname()[1]
        proc = subprocess.Popen([BINARY, str(cls.port), TOKEN])
        cls.addClassCleanup(proc.wait, timeout=5)
        cls.addClassCleanup(proc.kill)
        deadline = time.monotonic() + 5
        while True:
            try:
                with cls.connect():
                    break
            except ConnectionRefusedError:
                if proc.poll() is not None or time.monotonic() >= deadline:
                    raise
                time.sleep(0.02)

    @classmethod
    def connect(cls):
        return socket.create_connection(("127.0.0.1", cls.port), timeout=5)

    def receive(self, sock):
        with http.client.HTTPResponse(sock) as response:
            response.begin()
            data = response.read()
            self.assertEqual(response.getheader("Content-Type"), "application/json")
            self.assertEqual(response.getheader("Connection"), "close")
            self.assertEqual(response.getheader("Content-Length"), str(len(data)))
            self.assertIsNone(response.getheader("Location"))
            self.assertEqual(sock.recv(1), b"")
            return response.status, response.headers, json.loads(data)

    def exchange(self, *chunks, eof=False):
        with self.connect() as sock:
            for chunk in chunks:
                sock.sendall(chunk)
                if len(chunks) > 1:
                    time.sleep(0.02)
            if eof:
                sock.shutdown(socket.SHUT_WR)
            return self.receive(sock)

    def reject(self, request, status, **kwargs):
        actual, headers, body = self.exchange(request, **kwargs)
        self.assertEqual(actual, status)
        self.assertEqual(body, {"status": "error"})
        return headers

    def test_routes_and_byte_framing(self):
        body = '{"name":"Луна"}'.encode()
        raw = create(body)
        separator = raw.index(b"\r\n\r\n")
        split = raw.index("Л".encode()) + 1
        status, _, reply = self.exchange(raw[:separator + 3], raw[separator + 3:split], raw[split:])
        self.assertEqual(status, 201)
        self.assertEqual(reply, {"method": "POST", "key": "New_1", "body": body.decode()})
        for method, suffix in (("GET", ""), ("POST", "/resume")):
            key = "aB_9-" * 12 + "xY_z"
            with self.subTest(method=method):
                status, _, reply = self.exchange(
                    wire(method, f"{BASE}/{key}{suffix}", ("Content-Length", "0"))
                )
                self.assertEqual(status, 200)
                self.assertEqual(reply, {"method": method, "key": key, "body": ""})

    def test_all_routes_require_bearer(self):
        for request in (
            create(b"{}", auth=False),
            wire("GET", BASE + "/abc", auth=False),
            wire("POST", BASE + "/abc/resume", auth=False),
            wire("GET", BASE + "/abc", ("Authorization", "Bearer wrong"), auth=False),
        ):
            self.assertEqual(self.reject(request, 401)["WWW-Authenticate"], "Bearer")

    def test_routes_and_methods(self):
        for method, path, allowed in (
            ("GET", BASE, "POST"),
            ("POST", BASE + "/abc", "GET"),
            ("GET", BASE + "/abc/resume", "POST"),
        ):
            self.assertEqual(self.reject(wire(method, path), 405)["Allow"], allowed)
        for path in ("/", "/v1/other", BASE + "/abc/restart", BASE + "/abc/resume/"):
            self.reject(wire("GET", path), 404)
        for key in ("", "a" * 65, "a%2fb", "a.b", "a?b"):
            self.reject(wire("GET", BASE + "/" + key), 400)
        for key in ("", "a" * 65, "a/b"):
            self.reject(wire("POST", BASE, ("Idempotency-Key", key)), 400)
        self.reject(wire("GET", BASE + "/missing"), 404)
        self.reject(wire("GET", BASE + "/redirect"), 500)

    def test_duplicate_and_malformed_headers(self):
        for headers in (
            (("authorization", "Bearer " + TOKEN),),
            (("X-Test", "a"), ("x-test", "b")),
            (("Content-Length", "0"), ("content-length", "0")),
            (("Authorization ", "Bearer " + TOKEN),),
            (("X-Test", "value\r\n continued"),),
            (("X-Test", "\x00"),),
            (("Transfer-Encoding", "chunked"),),
            (("Expect", "100-continue"),),
        ):
            with self.subTest(headers=headers):
                self.reject(wire("GET", BASE + "/abc", *headers), 400)

    def test_body_length_and_media_type(self):
        base_headers = (("Idempotency-Key", "new"), ("Content-Type", "application/json"))
        self.reject(wire("POST", BASE, *base_headers), 400)
        for length in ("", "0", "+2", "-2", "2, 2", "2 0"):
            self.reject(wire("POST", BASE, *base_headers, ("Content-Length", length)), 400)
        for length in ("1048577", "9" * 100):
            self.reject(wire("POST", BASE, *base_headers, ("Content-Length", length)), 413)
        self.reject(wire("POST", BASE, *base_headers, ("Content-Length", "2"), body=b"{"), 400, eof=True)
        self.reject(wire("POST", BASE, *base_headers, ("Content-Length", "2"), body=b"{}x"), 400)
        self.reject(create(b"\xff"), 400)
        self.reject(wire("POST", BASE, ("Idempotency-Key", "a"), ("Content-Length", "2")), 415)
        self.reject(create(b"{}").replace(b"application/json", b"text/plain"), 415)
        for method, path in (("GET", BASE + "/abc"), ("POST", BASE + "/abc/resume")):
            self.reject(wire(method, path, ("Content-Length", "1")), 400)
            self.reject(wire(method, path, body=b"x"), 400)
        self.reject(wire("GET", BASE + "/abc", ("X-Large", "x" * 16384)), 413)

    def test_body_at_limit(self):
        body = b'"' + b"x" * (1048576 - 2) + b'"'
        status, _, reply = self.exchange(create(body))
        self.assertEqual(status, 201)
        self.assertEqual(reply["body"], body.decode())

    def test_header_and_body_deadlines(self):
        for partial in (b"GET /", create(b"{}")[:-1]):
            with self.subTest(partial=partial):
                started = time.monotonic()
                with self.connect() as sock:
                    sock.sendall(partial)
                    self.assertEqual(sock.recv(1), b"")
                self.assertLess(time.monotonic() - started, 4)
                self.assertEqual(self.exchange(wire("GET", BASE + "/next"))[0], 200)

    def test_stalled_response_write_releases_listener(self):
        with socket.socket() as stalled:
            stalled.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            stalled.settimeout(5)
            stalled.connect(("127.0.0.1", self.port))
            stalled.sendall(wire("GET", BASE + "/large_reply"))
            self.assertEqual(stalled.recv(1), b"H")
            started = time.monotonic()
            self.assertEqual(self.exchange(wire("GET", BASE + "/next"))[0], 200)
            self.assertLess(time.monotonic() - started, 4)

    def test_bind_conflict_returns_error(self):
        proc = subprocess.run(
            [BINARY, str(self.port), TOKEN], capture_output=True, timeout=5,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn(b"gateway bind", proc.stderr)


if __name__ == "__main__":
    unittest.main()
