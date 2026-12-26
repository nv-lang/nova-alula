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
    /build/<rev>?key=<K>  the check under the key K: the n-th DISTINCT key gets the n-th line of the file of the third
                  argument (the last line repeats); the answer is kept under the key. `CLOSE` — the connection is closed
                  without an answer, a number — that status, `SLOW` — the reply comes 1.5 s late. Without `key` the key
                  is the number of the request.
    /status/<K>   what the check answered under the key K: the same answer, or the line after `CLOSE` (what the check
                  came to, once its reply was lost); 404 when no check was asked under that key — the stand-in holds
                  nothing for it. "<hits>.status" can make the status of one key fail (a number) or empty (`EMPTY`).
                  (The executor proof, cases 13–25.)
Run: python3 server.py <port> <hits file> [<answers file> [<the number of the check whose reply is lost on the way>]]
"""
import os
import sys
import time
import threading

LOCK = threading.Lock()
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def build_check(self, path, query):
        """The routes of a build check. The answer is bound to the KEY of the request, as a real check is: the same
        key asks the same answer, another key is another check. The keys are kept beside the hits, in "<hits>.keys"."""
        answers = [l for l in open(sys.argv[3]).read().split("\n") if l]
        with LOCK:
            store = {}
            order = []
            if os.path.exists(sys.argv[2] + ".keys"):
                for line in open(sys.argv[2] + ".keys").read().split("\n"):
                    if "\t" in line:
                        k, a = line.split("\t", 1)
                        store[k] = a
                        order.append(k)
            builds = sum(1 for l in open(sys.argv[2]) if l.startswith("GET /build/")) if os.path.exists(sys.argv[2]) else 0
            if path.startswith("/build/"):
                key = query[4:] if query.startswith("key=") else str(builds + 1)
                number = builds + 1
                if key not in store:
                    answer = answers[len(order)] if len(order) < len(answers) else (answers[-1] if answers else "")
                    store[key] = answer
                    order.append(key)
                    with open(sys.argv[2] + ".keys", "a") as f:
                        f.write(key + "\t" + answer + "\n")
                answer = store[key]
                shown = "%s?key=%s" % (path, key)
            else:
                key = path[len("/status/"):]
                number = 0
                shown = path
                if key not in store:
                    with open(sys.argv[2], "a") as f:
                        f.write("GET %s auth=%s\n" % (shown, "yes" if self.headers.get("Authorization") else "no"))
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                answer = store[key]
                # a check answered by `CLOSE` lost its reply: the status is what it came to
                if answer == "CLOSE" and order.index(key) + 1 < len(answers):
                    answer = answers[order.index(key) + 1]
            # the stand can make the status itself fail for one key (the executor proof, step 0): "<hits>.status" holds
            # lines "<key><TAB>503" — that status; "<key><TAB>EMPTY" — 200 with an empty body
            if not path.startswith("/build/") and os.path.exists(sys.argv[2] + ".status"):
                for line in open(sys.argv[2] + ".status").read().split("\n"):
                    if line.startswith(key + "\t"):
                        forced = line.split("\t", 1)[1]
                        if forced == "EMPTY":
                            answer = ""
                        elif forced.isdigit():
                            with open(sys.argv[2], "a") as f:
                                f.write("GET %s auth=%s\n" % (shown, "yes" if self.headers.get("Authorization") else "no"))
                            self.send_response(int(forced))
                            self.send_header("Content-Length", "0")
                            self.end_headers()
                            return
            with open(sys.argv[2], "a") as f:
                f.write("GET %s auth=%s\n" % (shown, "yes" if self.headers.get("Authorization") else "no"))
            # the reply of this check is lost on the way (the fourth argument): the check answered, the client never heard
            if len(sys.argv) > 4 and path.startswith("/build/") and number == int(sys.argv[4]):
                self.close_connection = True
                self.connection.close()
                return
            if answer == "SLOW":
                time.sleep(1.5)
                at = order.index(key) + 1
                answer = answers[at] if at < len(answers) else (answers[-1] if answers else "")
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

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if len(sys.argv) > 3 and (path.startswith("/build/") or path.startswith("/status/")):
            self.build_check(path, query)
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
