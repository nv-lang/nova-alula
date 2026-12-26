"""The CI stand-in of the proof: a local HTTP server with the named routes of a build check.

Every request is one line of the file given as the second argument ("<method> <path>"), so the proof counts the real
calls. Routes:
    /ok           200, body `passed`
    /pending      200, body `pending`
    /words        200, a body of two words
    /big          200, a body over the bound of the client
    /status/502   502
    /redirect     302 to /ok (the client must not follow)
    /close        the connection is closed without an answer
    /slow         200 after 8 s (over the bound of the client)
    /build/<rev>  200, the n-th line of the file of the third argument (the last line repeats); `CLOSE` — the connection is
                  closed without an answer, a number — that status, `SLOW` — the reply comes 1.5 s late (the
                  executor proof, cases 13–24)
    /status/<n>   the same: the line n, or the line after `CLOSE` (what the check came to, once its reply was lost)
Run: python3 server.py <port> <hits file> [<answers file>]
"""
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        # the routes of a build check (the executor proof): the answers are the lines of the file of the third argument,
        # one per call in order (the last line repeats): the body of a 2xx, or `CLOSE` — the connection is closed
        # without an answer, or a number — that status. The header of authorization is named in the hits, not its value.
        if len(sys.argv) > 3 and (path.startswith("/build/") or path.startswith("/status/")):
            # the number of the check is counted before this request is written into the hits
            builds = sum(1 for l in open(sys.argv[2]) if l.startswith("GET /build/")) if os.path.exists(sys.argv[2]) else 0
            with open(sys.argv[2], "a") as f:
                f.write("GET %s auth=%s\n" % (path, "yes" if self.headers.get("Authorization") else "no"))
            lines = [l for l in open(sys.argv[3]).read().split("\n") if l] if len(sys.argv) > 3 else []
            # the lookup of a call that lost its reply holds what the check said — the line after `CLOSE`
            if path.startswith("/build/"):
                n = builds + 1
            elif lines and len(lines) >= 2 and lines[int(path[8:]) - 1] == "CLOSE":
                n = int(path[8:]) + 1
            else:
                n = int(path[8:])
            answer = lines[n - 1] if lines and n - 1 < len(lines) else (lines[-1] if lines else "")
            if answer == "SLOW":
                # the request reached the check; its reply comes late (the executor proof kills the executor meanwhile)
                time.sleep(1.5)
                answer = lines[n] if lines and n < len(lines) else ""
            if answer == "CLOSE":
                self.close_connection = True
                self.connection.close()
                return
            if answer.isdigit():
                self.send_response(int(answer))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = answer.encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except BrokenPipeError:
                pass   # the client was killed meanwhile (the executor proof, case 24)
            return
        with open(sys.argv[2], "a") as f:
            f.write("GET %s\n" % self.path)
        if path == "/close":
            self.close_connection = True
            self.connection.close()
            return
        if path == "/slow":
            time.sleep(8)
            body = b"late"
        elif path == "/ok":
            body = b"passed"
        elif path == "/pending":
            body = b"pending"
        elif path == "/words":
            body = b"two words"
        elif path == "/big":
            body = b"x" * 100000
        elif path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        elif path.startswith("/status/"):
            self.send_response(int(path[8:]))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
