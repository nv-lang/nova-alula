"""Install only the CLI and the user bundle in an empty directory."""
from pathlib import Path
import tempfile, subprocess, shutil, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

here = Path(__file__).resolve().parent
calls = []
class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        calls.append(self.path)
        code, data = outcomes.pop(0)
        if not code:
            self.close_connection = True
            return
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def cli(*args, rc=0, reason=None):
    p = subprocess.run(["./alula", *args], cwd=root, capture_output=True, text=True, timeout=12)
    assert p.returncode == rc, (args, p.returncode, p.stdout, p.stderr, calls)
    if reason:
        assert reason in p.stderr, p.stderr
    return p.stdout


def start(rc):
    return cli("start", "poll.alula.md", "--registry", "registry.md",
               "--config", "executor.toml", "--input", "input.json", rc=rc).split()[1]


with tempfile.TemporaryDirectory() as d, ThreadingHTTPServer(("127.0.0.1", 0), Provider) as http:
    root = Path(d)
    shutil.copy2(sys.argv[1], root / "alula")
    for f in ("registry.md", "input.json", "poll.alula.md"):
        shutil.copyfile(here / f, root / f)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    config = root / "executor.toml"
    config.write_text(f'loopback_port = {http.server_port}\nget = "build"\nlookup = "status"\ntimer = true\n')
    outcomes = [(200, b"pending"), (200, b"passed")]
    instance = start(3)
    path = root / ".alula" / instance
    assert len(calls) == 1
    state_files = [path / name for name in ("inst.snapshot", "inst.events", "inst.journal")]
    before = [file.read_bytes() for file in state_files]
    saved_config = path / "executor.toml"
    original_binding = saved_config.read_bytes()
    saved_config.write_bytes(original_binding.replace(b'get = "build"', b'get = "other"'))
    cli("resume", instance, rc=1, reason="artifacts changed")
    assert len(calls) == 1
    assert [file.read_bytes() for file in state_files] == before
    saved_config.write_bytes(original_binding)
    print("PASS waiting snapshot and both journals untouched by a binding mismatch")
    assert "finished Done" in cli("resume", instance)
    assert len(calls) == 2 and calls[0] != calls[1]
    assert "finished Done" in cli("resume", instance) and len(calls) == 2
    print("PASS timer and restart")
    outcomes = [(401, b"passed")]
    denied = start(1)
    assert "http1 401:" in (root / ".alula" / denied / "inst.journal").read_text()
    print("PASS 401 is data")
    outcomes = [(0, b""), (503, b"unavailable"), (200, b"passed")]
    lost = start(3)
    assert calls[-1] == f"/build/abc123?key={lost}-http-1"
    cli("resume", lost, rc=3)
    assert "finished Done" in cli("resume", lost)
    assert calls[-2:] == [f"/status/{lost}-http-1"] * 2 and len(calls) == 6
    print("PASS lost response, inconclusive status, resolution without repeat")
    (path / "executor.toml").write_text(config.read_text().replace('get = "build"', 'get = "other"'))
    cli("resume", instance, rc=1, reason="artifacts changed")
    assert len(calls) == 6
    print("PASS binding pin")
    http.shutdown()
