"""Run from a Linux checkout with a locally built CLI. No external writes."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CLI = Path(sys.argv[1]).resolve()
ADAPTER = HERE.parents[1] / "src/service_adapters/gitlab.nv"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return sha(path.read_bytes())


def check(kind, deny=False, lost=False, server=None, create=False, revoke=False):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        mount = root / "operator"
        op = "create-issue" if create else "pipeline-status"
        dest = mount / op
        dest.mkdir(parents=True)
        request = dict(project=42, pipeline=123)
        body = dict(project_id=42, id=123, status="success")
        write(root / "input.json", {"request": {"$variant": "GitLabRequest", "name": "PipelineStatus",
                                               "fields": request}})
        if create:
            write(root / "input.json", {"request": {"$variant": "GitLabRequest", "name": "CreateIssue",
                                                    "fields": {"project": 42, "title": "demo"}}})
        if kind == "http":
            (dest / "ca.pem").write_bytes(server.pem)
            (dest / "reader.token").write_text(server.token)
            grant = dict(route_id=op, method="POST" if create else "GET", host="fixture.test",
                         port=server.server_port, peer_ip="127.0.0.1", allow_private=True,
                         ca_sha256=sha(server.pem), credential_ref="reader")
        elif kind == "native":
            grant = dict(**request, status="success")
        elif kind == "process":
            program = root / "fixture"
            program.write_text("#!/bin/sh\necho called >> calls\necho '" + json.dumps(body) + "'\n"
                               + ("exit 1\n" if lost else ""))
            program.chmod(0o700)
            grant = dict(program=str(program), folder=work, argv=["pipeline-status", "42", "123"])
        else:
            wire = b'{"case":"PipelineStatus","fields":{"pipeline":"123","project":"42"}}'
            grant = dict(request=sha(wire), status=200, body=json.dumps(body))
        pin = write(dest / "grant.json", grant)
        operations = [dict(operation_id=name, route_id=name, transport=kind,
                           resources=["42"] if not deny and name == op else [],
                           transport_identity=pin) for name in ("pipeline-status", "create-issue", "close-issue")]
        binding = dict(adapter_id="gitlab-stand", adapter_version="1",
                       adapter_digest=sha(ADAPTER.read_bytes()), operations=operations)
        digest = write(mount / "binding.json", binding)
        (root / "executor.toml").write_text("service_gitlab = " + json.dumps([str(mount), digest]) + "\n")

        def run(*args, expected=0):
            p = subprocess.run([CLI, *args], cwd=root, capture_output=True, text=True, timeout=30)
            assert p.returncode == expected, (kind, args, p.returncode, p.stdout, p.stderr)
            return p.stdout

        run("prepare", HERE / "gitlab.alula.md", "--id", "sample", "--registry", HERE / "registry.md",
            "--config", "executor.toml", "--input", "input.json")
        if revoke:
            (dest / "grant.json").unlink()
        deny = deny or revoke
        code = 1 if deny else 3 if lost else 0
        result = run("resume", "sample", expected=code)
        if not deny and not lost:
            assert "finished Done" in result and ("457" if create else "success") in result, result
        if lost:
            assert "unknown" in result, result
        replay = run("resume", "sample", expected=code)
        if not lost:
            assert result == replay
        if lost:
            store = root / ".alula/sample"
            artifact = (store / "artifact").read_text()
            fingerprint = sha((store / "inst.gitlab-1.body").read_bytes())
            key = sha(f"receipt-v1:{sha(b'sample')}:{sha(b'gitlab-1')}:{artifact}:{fingerprint}".encode())
            receipts = mount / "receipts"
            receipts.mkdir()
            path = receipts / (key + ".json")
            reply = dict(iid=457, project_id=42, title="demo") if create else body
            receipt = dict(instance="sample", request="gitlab-1", artifact=artifact,
                           input_sha256=fingerprint, operation=op, receipt_id="accepted-1",
                           status=201 if create else 200, body=json.dumps(reply))
            for bad in (dict(instance="other"), dict(input_sha256="0" * 64), dict(body="{}")):
                write(path, {**receipt, **bad})
                assert "unknown" in run("resume", "sample", expected=3)
            write(path, receipt)
            resolved = run("resume", "sample")
            assert "finished Done" in resolved, resolved
            path.unlink()
            assert run("resume", "sample") == resolved
        if kind == "process":
            calls = root / "calls"
            assert (calls.read_text().splitlines() if calls.exists() else []) == ([] if deny else ["called"])
        if server:
            for file in (root / ".alula").rglob("*"):
                if file.is_file():
                    assert server.token.encode() not in file.read_bytes()
        print("PASS", kind, "deny", deny, "lost", lost)


if __name__ == "__main__":
    for transport in ("native", "process", "mock"):
        check(transport)
    check("process", deny=True)
    check("process", revoke=True)
    check("process", lost=True)
