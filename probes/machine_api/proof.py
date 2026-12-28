"""Exercise a generated GitLabStand HTTP host against real process grants."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import secrets
import signal
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

SERVICE = Path(__file__).resolve().parent.parent / "service037"
ADAPTER = SERVICE.parents[1] / "src/service_adapters/gitlab.nv"
ADDRESS = "127.0.0.1"
INSTANCES = "/v1/instances"
TIMEOUT = 30
TITLE = "machine API: two words"
CREATE = ["create-issue", "42", TITLE]
PIPELINE = ["pipeline-status", "42", "123"]
CLOSE = ["close-issue", "42", "457"]


def input_body(name, **fields):
    return json.dumps({"request": {
        "$variant": "GitLabRequest", "name": name, "fields": fields,
    }}, separators=(",", ":")).encode()


CREATE_BODY = input_body("CreateIssue", project=42, title=TITLE)
PIPELINE_BODY = input_body("PipelineStatus", project=42, pipeline=123)
DENIED_BODY = input_body("CloseIssue", project=42, issue=457)


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


def write_json(path, value):
    data = json.dumps(value).encode()
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


class Fixture:
    def __init__(self, cwd):
        self.cwd = cwd
        cwd.mkdir(mode=0o700)
        shutil.copyfile(SERVICE / "gitlab.alula.md", cwd / "machine.alula.md")
        shutil.copyfile(SERVICE / "registry.md", cwd / "registry.md")
        operator = cwd / "operator"
        child = cwd / "child"
        child.mkdir()
        self.calls_file = child / "calls.jsonl"
        self.lose_reply = child / "lose-reply"
        program = child / "fixture"
        program.write_text(f"#!{sys.executable}\n" + """
import json
import os
from pathlib import Path
import sys
import time

args = sys.argv[1:]
# Every launch counts, including one with incorrect argv. Each frame is one append.
fd = os.open("calls.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
with os.fdopen(fd, "wb", buffering=0) as ledger:
    ledger.write((json.dumps(args) + "\\n").encode())
    os.fsync(ledger.fileno())
if args[0] == "create-issue":
    if Path("hold").exists():
        Path("accepted").touch()
        while Path("hold").exists():
            time.sleep(0.01)
    # Give concurrent HTTP requests a window to overlap dispatch.
    time.sleep(0.25)
    if Path("lose-reply").exists():
        sys.exit(1)
    print(json.dumps({"project_id": 42, "iid": 457, "title": args[2]}))
elif args[0] == "pipeline-status":
    print(json.dumps({"project_id": 42, "id": 123, "status": "success"}))
else:
    sys.exit(2)
""", encoding="utf-8")
        program.chmod(0o700)
        operations = []
        for argv in (CREATE, PIPELINE, CLOSE):
            operation = argv[0]
            route = operator / operation
            route.mkdir(parents=True)
            pin = write_json(route / "grant.json", {
                "program": str(program), "folder": str(child), "argv": argv,
            })
            operations.append(dict(
                operation_id=operation, route_id=operation, transport="process",
                resources=[] if argv == CLOSE else ["42"], transport_identity=pin,
            ))
        digest = write_json(operator / "binding.json", dict(
            adapter_id="gitlab-stand", adapter_version="1",
            adapter_digest=hashlib.sha256(ADAPTER.read_bytes()).hexdigest(),
            operations=operations,
        ))
        (cwd / "executor.toml").write_text(
            "service_gitlab = " + json.dumps([str(operator), digest]) + "\n",
            encoding="utf-8",
        )

    def expect_calls(self, *expected):
        actual = []
        if self.calls_file.exists():
            actual = [json.loads(line) for line in self.calls_file.read_bytes().splitlines()]
        expect(actual == list(expected), f"process argv ledger {actual!r}, expected {expected!r}")

    def snapshot(self):
        return {
            str(path.relative_to(self.cwd)): path.read_bytes() if path.is_file() else None
            for path in self.cwd.rglob("*")
        }


def cli_probe(cli, fixture):
    def run(code, *args):
        process = subprocess.run(
            [cli, *args], cwd=fixture.cwd, capture_output=True, text=True, timeout=TIMEOUT,
        )
        expect(process.returncode == code,
               f"CLI {args!r}: expected {code}, got {process.returncode}\n"
               f"{process.stdout}{process.stderr}")
        return process.stdout

    def prepare(key, body):
        (fixture.cwd / "input.json").write_bytes(body)
        run(0, "prepare", "machine.alula.md", "--id", key, "--registry", "registry.md",
            "--config", "executor.toml", "--input", "input.json")

    for key, body in (("create", CREATE_BODY), ("pipeline", PIPELINE_BODY),
                      ("denied", DENIED_BODY), ("lost", CREATE_BODY),
                      ("wrong-argv", input_body("CreateIssue", project=42, title="different title"))):
        prepare(key, body)
    fixture.expect_calls()
    for key, output in (("create", "457"), ("pipeline", "success")):
        result = run(0, "resume", key)
        expect("finished Done" in result and output in result, result)
    for key in ("denied", "wrong-argv"):
        result = run(1, "resume", key)
        expect("finished Failed" in result, result)
    fixture.expect_calls(CREATE, PIPELINE)

    fixture.lose_reply.touch()
    result = run(3, "resume", "lost")
    expect("unknown" in result, result)
    fixture.expect_calls(CREATE, PIPELINE, CREATE)
    fixture.lose_reply.unlink()
    result = run(3, "resume", "lost")
    expect("unknown" in result, result)
    fixture.expect_calls(CREATE, PIPELINE, CREATE)
    print("PASS CLI fixture: exact argv, denied grant, argv mismatch, "
          "and lost response without replay", flush=True)


class Host:
    def __init__(self, binary, cwd, *, token_name="token"):
        self.binary = binary
        self.cwd = cwd
        self.token = secrets.token_hex(24)
        self.token_file = cwd / token_name
        with os.fdopen(os.open(self.token_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                       "w", encoding="ascii") as stream:
            stream.write(self.token)
        with socket.socket() as listener:
            listener.bind((ADDRESS, 0))
            self.port = listener.getsockname()[1]

    def request(self, method, key, *, body=None, resume=False, auth=True, timeout=TIMEOUT):
        path = INSTANCES
        headers = {}
        if auth is True:
            headers["Authorization"] = f"Bearer {self.token}"
        elif isinstance(auth, str):
            headers["Authorization"] = f"Bearer {auth}"
        if body is not None:
            headers.update({"Idempotency-Key": key, "Content-Type": "application/json"})
        else:
            path += f"/{key}"
            if resume:
                path += "/resume"
        connection = HTTPConnection(ADDRESS, self.port, timeout=timeout)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def post(self, key, body, **kwargs):
        return self.request("POST", key, body=body, **kwargs)

    def get(self, key, **kwargs):
        return self.request("GET", key, **kwargs)

    def resume(self, key, **kwargs):
        return self.request("POST", key, resume=True, **kwargs)

    @contextmanager
    def running(self):
        # Keep host diagnostics outside the persistent cwd so GET snapshots can
        # include every host file, even when the host writes access logs to stdout.
        with tempfile.TemporaryFile() as log:
            process = subprocess.Popen(
                [self.binary, str(self.port), self.token_file], cwd=self.cwd,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                deadline = time.monotonic() + TIMEOUT
                while True:
                    expect(process.poll() is None, f"host exited during startup ({process.returncode})")
                    try:
                        ready = self.get("readiness", timeout=0.5)
                    except (OSError, EOFError):
                        expect(time.monotonic() < deadline, "host startup timed out")
                        time.sleep(0.05)
                    else:
                        status(ready, 404, "authenticated readiness GET")
                        break
                yield process
            except Exception:
                log.seek(0, os.SEEK_END)
                log.seek(max(0, log.tell() - 8192))
                tail = log.read().decode(errors="replace").replace(self.token, "[token]")
                if tail:
                    print(f"Host log tail:\n{tail}", file=sys.stderr)
                raise
            finally:
                # A hard restart exercises persisted state without a shutdown flush.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=TIMEOUT)


def status(response, code, label):
    expect(response[0] == code, f"{label}: expected HTTP {code}, got {response!r}")


def outcome(response, code, state, label, result=None):
    status(response, code, label)
    payload = json.loads(response[1])
    expect(isinstance(payload, dict) and payload.get("status") == state,
           f"{label}: expected status {state!r}, got {payload!r}")
    if result is not None:
        expect(payload.get("result") == result, f"{label}: expected result {result!r}, got {payload!r}")


def finished(response, label, expected="457"):
    outcome(response, 200, "finished", label, result=expected)


def unknown(response, label):
    outcome(response, 202, "unknown", label)


def read_only(host, fixture, key, expected):
    before = fixture.snapshot()
    for _ in range(3):
        actual = host.get(key)
        expect(actual == expected, f"GET {key}: expected cached {expected!r}, got {actual!r}")
    after = fixture.snapshot()
    changed = sorted(name for name in before.keys() | after.keys()
                     if name not in before or name not in after or before[name] != after[name])
    expect(not changed, f"GET {key} modified persistent files: {changed}")


def parallel_posts(host, key):
    count = 8
    gate = threading.Barrier(count)

    def submit():
        gate.wait(timeout=TIMEOUT)
        return host.post(key, CREATE_BODY)

    with ThreadPoolExecutor(max_workers=count) as pool:
        pending = [pool.submit(submit) for _ in range(count)]
        return [future.result(timeout=TIMEOUT) for future in pending]


def http_probe(host, fixture):
    with host.running():
        for auth in (False, "wrong-token"):
            status(host.post("parallel", CREATE_BODY, auth=auth), 401, "unauthorized POST")
            status(host.get("parallel", auth=auth), 401, "unauthorized GET")
            status(host.resume("parallel", auth=auth), 401, "unauthorized resume")
        missing = host.get("parallel")
        status(missing, 404, "missing GET after unauthorized requests")
        status(host.resume("parallel"), 404, "missing resume")
        read_only(host, fixture, "parallel", missing)
        fixture.expect_calls()

        responses = parallel_posts(host, "parallel")
        for response in responses:
            if response[0] == 202:
                unknown(response, "in-flight duplicate")
            else:
                finished(response, "parallel POST")
        completed = host.get("parallel")
        finished(completed, "parallel POST cached result")
        fixture.expect_calls(CREATE)
        expect(host.post("parallel", CREATE_BODY) == completed, "finished POST did not replay")
        status(host.post("parallel", PIPELINE_BODY), 409, "different valid body")
        status(host.post("parallel", CREATE_BODY + b"\n"), 409, "different bytes, same JSON")
        read_only(host, fixture, "parallel", completed)
        fixture.expect_calls(CREATE)
        finished(host.post("positive-control", PIPELINE_BODY), "conflicting body under a fresh key", "success")
        fixture.expect_calls(CREATE, PIPELINE)
        print("PASS HTTP authentication, parallel POST, cached GET, and pre-dispatch conflict", flush=True)

        denied = host.post("denied", DENIED_BODY)
        outcome(denied, 422, "refused", "denied operation")
        fixture.expect_calls(CREATE, PIPELINE)

        fixture.lose_reply.touch()
        lost = host.post("lost", CREATE_BODY)
        unknown(lost, "lost response")
        fixture.expect_calls(CREATE, PIPELINE, CREATE)
        # A re-dispatch would now succeed, and append another ledger entry.
        fixture.lose_reply.unlink()
        read_only(host, fixture, "lost", lost)
        expect(host.post("lost", CREATE_BODY) == lost, "unknown POST did not replay")
        status(host.post("lost", PIPELINE_BODY), 409, "conflict on unknown key")
        unknown(host.resume("lost"), "resume without reconciliation evidence")
        fixture.expect_calls(CREATE, PIPELINE, CREATE)

    with host.running():
        fixture.expect_calls(CREATE, PIPELINE, CREATE)
        read_only(host, fixture, "parallel", completed)
        read_only(host, fixture, "lost", lost)
        status(host.post("lost", PIPELINE_BODY), 409, "conflict after restart")
        expect(host.post("parallel", CREATE_BODY) == completed, "finished POST lost across restart")
        expect(host.post("lost", CREATE_BODY) == lost, "unknown POST lost across restart")
        finished(host.resume("parallel"), "finished resume after restart")
        unknown(host.resume("lost"), "unknown resume after restart")
        fixture.expect_calls(CREATE, PIPELINE, CREATE)
    print("PASS HTTP denial, lost response, hard restart, and explicit resume", flush=True)
    child = fixture.calls_file.parent
    (child / "hold").touch()
    with host.running() as process, ThreadPoolExecutor(max_workers=1) as pool:
        request = pool.submit(host.post, "crash", CREATE_BODY)
        try:
            deadline = time.monotonic() + TIMEOUT
            while not (child / "accepted").exists():
                expect(time.monotonic() < deadline, "receiver failed to commit")
                time.sleep(0.01)
            process.kill()
            process.wait(timeout=TIMEOUT)
        finally:
            (child / "hold").unlink()
        try:
            request.result(timeout=TIMEOUT)
        except OSError:
            pass
        else:
            raise AssertionError("HTTP response unexpectedly received after SIGKILL")
    with host.running():
        unknown(host.get("crash"), "read after kill")
        unknown(host.post("crash", CREATE_BODY), "duplicate after kill")
        unknown(host.resume("crash"), "resume after kill")
        fixture.expect_calls(CREATE, PIPELINE, CREATE, CREATE)
        source = fixture.cwd / "machine.alula.md"
        original = source.read_bytes()
        source.write_bytes(original + b"\n")
        status(host.post("changed", CREATE_BODY), 409, "machine digest changed")
        source.write_bytes(original)
        fixture.expect_calls(CREATE, PIPELINE, CREATE, CREATE)
    print("PASS killed host after durable receiver append, one dispatch and changed source rejected")


def executable(parser, path):
    if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
        parser.error(f"expected an absolute executable file path, got {path}")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("alula", type=Path)
    parser.add_argument("host", type=Path, nargs="?")
    parser.add_argument("--cli-only", action="store_true", help="validate only the real CLI fixture")
    args = parser.parse_args()
    if args.cli_only == (args.host is not None):
        parser.error("supply either an absolute generated host path or --cli-only")
    cli = executable(parser, args.alula)
    host_binary = None if args.cli_only else executable(parser, args.host)
    with tempfile.TemporaryDirectory(prefix="alula-machine-api-") as work:
        root = Path(work).resolve()
        cli_probe(cli, Fixture(root / "cli"))
        if host_binary is not None:
            fixture = Fixture(root / "http")
            http_probe(Host(host_binary, fixture.cwd), fixture)


if __name__ == "__main__":
    main()
