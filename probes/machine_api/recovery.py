"""Check recovery and deployment guards using the real generated HTTP host."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
import traceback

from proof import (
    CREATE, CREATE_BODY, PIPELINE, PIPELINE_BODY, TIMEOUT, Fixture, Host,
    cli_probe, executable, expect, finished, read_only, status, unknown, write_json,
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def instance_id(key):
    return "api-" + digest(key.encode())


def receipt(fixture, instance):
    # The receiver fsyncs its own ledger before losing the response. The
    # fixture's deterministic issue ID is the external result of that action.
    fixture.expect_calls(CREATE)
    request = "gitlab-1"
    store = fixture.cwd / ".alula" / instance
    artifact = (store / "artifact").read_text()
    fingerprint = digest((store / f"inst.{request}.body").read_bytes())
    address = f"receipt-v1:{digest(instance.encode())}:{digest(request.encode())}:{artifact}:{fingerprint}"
    path = fixture.cwd / "operator" / "receipts" / (digest(address.encode()) + ".json")
    path.parent.mkdir()
    return path, dict(
        instance=instance, request=request, artifact=artifact,
        input_sha256=fingerprint, operation=CREATE[0], receipt_id="accepted-1",
        status=201, body=json.dumps({"project_id": 42, "iid": 457, "title": CREATE[2]}),
    )


def publish(path, evidence):
    staging = path.with_suffix(".tmp")
    write_json(staging, evidence)
    staging.replace(path)


def recover(binary, fixture):
    host = Host(binary, fixture.cwd)
    key = "recover"
    with host.running():
        fixture.lose_reply.touch()
        lost = host.post(key, CREATE_BODY)
        unknown(lost, "response lost after receiver append")
        fixture.lose_reply.unlink()
        path, evidence = receipt(fixture, instance_id(key))
        for field, value in {
            "instance": "another-instance",
            "request": "another-request",
            "artifact": "0" * 64,
            "input_sha256": "0" * 64,
            "operation": PIPELINE[0],
            "receipt_id": "",
            "status": 200,
            "body": "{}",
        }.items():
            publish(path, {**evidence, field: value})
            read_only(host, fixture, key, lost)
            unknown(host.resume(key), f"receipt with wrong {field}")
            fixture.expect_calls(CREATE)
        print("PASS wrong receipt: all eight field mutations stayed HTTP 202 unknown, one dispatch",
              flush=True)
        publish(path, evidence)
        read_only(host, fixture, key, lost)
        expect(host.post(key, CREATE_BODY) == lost, "create replay consumed receipt")
        fixture.expect_calls(CREATE)
        print("PASS GET with valid receipt: cached HTTP 202, persistent snapshot unchanged",
              flush=True)

    with host.running():
        read_only(host, fixture, key, lost)
        completed = host.resume(key)
        finished(completed, "resume using independently published receipt")
        fixture.expect_calls(CREATE)
        path.unlink()
        read_only(host, fixture, key, completed)

    with host.running():
        read_only(host, fixture, key, completed)
        expect(host.resume(key) == completed, "reconciliation lost across restart")
        expect(host.post(key, CREATE_BODY) == completed, "reconciled result did not replay")
        fixture.expect_calls(CREATE)
    print("PASS valid receipt: explicit resume returned HTTP 200 result 457, durable with one dispatch",
          flush=True)


def simultaneous_owners(binary, fixture):
    owner = Host(binary, fixture.cwd)
    key = "shared"
    hold = fixture.calls_file.parent / "hold"
    accepted = hold.with_name("accepted")
    with ExitStack() as stack:
        stack.enter_context(owner.running())
        # Allocate the second port after the first listener is bound.
        contender = Host(binary, fixture.cwd, token_name="contender-token")
        stack.enter_context(contender.running())
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        hold.touch()
        request = pool.submit(owner.post, key, CREATE_BODY)
        try:
            deadline = time.monotonic() + TIMEOUT
            while not accepted.exists():
                expect(not request.done(), "owner returned before receiver reached the barrier")
                expect(time.monotonic() < deadline, "receiver never reached the barrier")
                time.sleep(0.01)
            fixture.expect_calls(CREATE)
            cached = contender.get(key)
            unknown(cached, "contender observes in-flight instance")
            read_only(contender, fixture, key, cached)
            status(contender.post(key, CREATE_BODY, timeout=3), 409, "second owner create")
            status(contender.resume(key, timeout=3), 409, "second owner resume")
            expect(not request.done(), "owner returned before the barrier was released")
            fixture.expect_calls(CREATE)
        finally:
            hold.unlink()
        completed = request.result(timeout=TIMEOUT)
        finished(completed, "first owner completed")
        read_only(contender, fixture, key, completed)
        expect(contender.post(key, CREATE_BODY) == completed, "second owner cannot replay")
        expect(contender.resume(key) == completed, "second owner cannot read via resume")
        fixture.expect_calls(CREATE)
    print("PASS simultaneous owners: second host GET 202, POST and resume 409, one dispatch",
          flush=True)


def deployment(binary, fixture):
    host = Host(binary, fixture.cwd)
    key = "pinned"
    with host.running():
        completed = host.post(key, PIPELINE_BODY)
        finished(completed, "deployment positive control", "success")
        for index, name in enumerate(("machine.alula.md", "registry.md", "executor.toml")):
            path = fixture.cwd / name
            original = path.read_bytes()
            fresh = f"fresh-{index}"
            path.write_bytes(original + b"\n")
            try:
                conflict = host.get(key)
                status(conflict, 409, f"GET with changed {name}")
                read_only(host, fixture, key, conflict)
                status(host.post(key, PIPELINE_BODY), 409, f"replay with changed {name}")
                status(host.resume(key), 409, f"resume with changed {name}")
                # Generated source and registry pins cover fresh keys as well.
                if name != "executor.toml":
                    status(host.post(fresh, PIPELINE_BODY), 409, f"fresh key with changed {name}")
                    status(host.get(fresh), 404, f"fresh key was not published with changed {name}")
                if name == "executor.toml":
                    finished(host.post(fresh, PIPELINE_BODY), "fresh key with new config", "success")
                    fixture.expect_calls(PIPELINE, PIPELINE)
                else:
                    fixture.expect_calls(PIPELINE)
            finally:
                path.write_bytes(original)
            read_only(host, fixture, key, completed)
        finished(host.post("fresh-restored", PIPELINE_BODY), "restored deployment", "success")
        fixture.expect_calls(PIPELINE, PIPELINE, PIPELINE)
    print("PASS deployment: existing routes 409 for source, registry and config changes, "
          "fresh keys reject source and registry changes but accept valid new config", flush=True)


def cli_recovery(cli, fixture):
    def run(code, *args):
        process = subprocess.run(
            [cli, *args], cwd=fixture.cwd, capture_output=True, text=True, timeout=TIMEOUT,
        )
        expect(process.returncode == code,
               f"CLI {args!r}: expected {code}, got {process.returncode}\n"
               f"{process.stdout}{process.stderr}")
        return process.stdout

    instance = "cli-recover"
    (fixture.cwd / "input.json").write_bytes(CREATE_BODY)
    run(0, "prepare", "machine.alula.md", "--id", instance, "--registry", "registry.md",
        "--config", "executor.toml", "--input", "input.json")
    fixture.lose_reply.touch()
    lost = run(3, "resume", instance)
    expect("unknown" in lost, lost)
    fixture.lose_reply.unlink()

    path, evidence = receipt(fixture, instance)
    publish(path, {**evidence, "instance": "another-instance"})
    wrong = run(3, "resume", instance)
    expect("unknown" in wrong, wrong)
    fixture.expect_calls(CREATE)

    publish(path, evidence)
    completed = run(0, "resume", instance)
    expect("finished Done" in completed and "457" in completed, completed)
    path.unlink()
    expect(run(0, "resume", instance) == completed, "CLI reconciliation did not persist")
    fixture.expect_calls(CREATE)
    print("PASS CLI recovery: wrong receipt stayed unknown, valid receipt completed with one dispatch",
          flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("alula", type=Path)
    parser.add_argument("host", type=Path)
    args = parser.parse_args()
    cli = executable(parser, args.alula.resolve())
    binary = executable(parser, args.host.resolve())
    failed = False
    with tempfile.TemporaryDirectory(prefix="alula-api-recovery-") as work:
        root = Path(work)
        for probe, tool in (
            (recover, binary), (simultaneous_owners, binary), (deployment, binary),
            (cli_recovery, cli), (cli_probe, cli),
        ):
            try:
                probe(tool, Fixture(root / probe.__name__))
            except Exception:
                traceback.print_exc()
                failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
