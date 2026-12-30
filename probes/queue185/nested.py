"""Queue over a nested parent: an unknown child, byte-stable passes and a restored child.

Run `python3 -IB probes/queue185/nested.py /absolute/path/to/alula` from the repository
root on Linux. No services, no builds. The only driven command is `alula queue FILE
--sha256 HEX`; the private instance is prepared and paused once with `resume --yield-child`
so that the queue receives a parent with a settled child and an undelivered reply.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

FIXTURE = Path(__file__).resolve().parent.parent / "nested185"
CHILD = "child-child-1.snapshot"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def proof(cli, root):
    def run(*args, rc=0):
        p = subprocess.run([str(cli), *args], cwd=root, capture_output=True, timeout=60)
        assert p.returncode == rc, (args, p.returncode, p.stdout, p.stderr)
        return p.stdout

    for name in ("parent.alula.md", "child.alula.md", "registry.md", "executor.toml", "input.json"):
        shutil.copyfile(FIXTURE / name, root / name)

    # The parent fixture: party `kid` of kind `child`, one request `child-1`.
    parent = (root / "parent.alula.md").read_text(encoding="utf-8")
    assert "| kid | child | machine child |" in parent and "Initial state: Call" in parent
    assert "output = input.value + 1" in (root / "child.alula.md").read_text(encoding="utf-8")
    value = json.loads((root / "input.json").read_bytes())["value"]
    run("prepare", "parent.alula.md", "--id", "nested", "--registry", "registry.md",
        "--config", "executor.toml", "--input", "input.json")
    d = root / ".alula" / "nested"
    artifact = (d / "artifact").read_text()
    assert len(artifact) == 64 and all(c in "0123456789abcdef" for c in artifact)

    def inventory():
        # Every regular file of the instance root, with its exact bytes.
        return {str(p.relative_to(root / ".alula")): p.read_bytes()
                for p in (root / ".alula").rglob("*") if p.is_file()}

    def data():
        return json.loads(json.loads((d / "inst.snapshot").read_bytes())["data"])

    def machine_started():
        events = (d / "child-child-1.events").read_bytes()
        return sum(json.loads(line)["event"]["code"] == "machine_started"
                   for line in events.splitlines())

    def claims():
        held = 0
        for slot in (1, 2, 3):
            path = root / ".alula" / f".queue-{slot}"
            if path.is_file() and path.read_text() != "free":
                held += 1
        return held

    manifest = root / "queue.json"
    plan = json.dumps(dict(version=1, items=[dict(id="nested", artifact=artifact, action="run")]),
                      separators=(",", ":")).encode()
    manifest.write_bytes(plan)
    pin = digest(plan)

    def queue(rc):
        p = subprocess.run([str(cli), "queue", "queue.json", "--sha256", pin], cwd=root,
                           capture_output=True, timeout=60)
        assert p.returncode == rc, (p.returncode, p.stdout, p.stderr)
        report = json.loads(p.stdout)
        assert report["version"] == 1 and report["sha256"] == pin and len(report["items"]) == 1
        row = report["items"][0]
        assert (row["id"], row["artifact"]) == ("nested", artifact), row
        return p.stdout, row

    # Child snapshot at yield-child: the leaf is terminal, the parent is in Call with the
    # request still open and its reply not yet delivered.
    assert b"child ready child-1" in run("resume", "nested", "--yield-child", rc=3)
    journal = (d / "inst.journal").read_bytes().splitlines()
    assert journal.count(b"admit child-1") == 1, journal
    assert journal.pop() == f"done child-1 applied {value + 1}".encode()
    child = json.loads((d / CHILD).read_bytes())
    assert type(child.get("step")) is int and isinstance(child.get("data"), str), child
    leaf = json.loads(child["data"])
    assert leaf["state"]["state"] == "Done", leaf
    open_requests = data()["open_requests"]
    assert len(open_requests) == 1, open_requests
    request = open_requests[0]
    assert (request["id"], request["party"]) == ("child-1", "child"), request
    assert data()["state"]["state"] == "Call", data()["state"]
    assert machine_started() == 1
    print("PASS child snapshot at yield-child: parent in Call, request child-1 of party child open")

    # Model the loss of the settlement and of the child publication: an admitted request
    # without its done line and without a proven leaf. The queue answers unknown, rc 3.
    saved = {name: (d / name).read_bytes() for name in (CHILD, "child-child-1.events")}
    def altered(field):
        outer = json.loads(saved[CHILD])
        state = json.loads(outer["data"])
        if field == "trace":
            state["trace"] = "foreign/child-1"
        else:
            state["pins"][field] = "0" * 64
        outer["data"] = json.dumps(state)
        return json.dumps(outer).encode()

    def check_unknown():
        before = inventory()
        for _ in range(2):
            _, row = queue(3)
            assert (row["status"], row["state"], row["reason"], row["request"]) == (
                "stopped", "Call", "unknown", "child-1"), row
            after = inventory()
            assert {k: v for k, v in after.items() if k.startswith("nested/")} == {
                k: v for k, v in before.items() if k.startswith("nested/")}
            assert claims() == 1

    # A recorded answer also needs the matching terminal snapshot.
    (d / CHILD).write_bytes(saved[CHILD][:-1])
    check_unknown()
    (d / "inst.journal").write_bytes(b"".join(line + b"\n" for line in journal))
    for content in (saved[CHILD][:-1], altered("trace"), altered("artifact_id"), altered("contract_id")):
        (d / CHILD).write_bytes(content)
        check_unknown()
    print("PASS torn and foreign child snapshots leave the parent unchanged")
    (d / CHILD).unlink()
    first, row = queue(3)
    assert (row["status"], row["state"], row["reason"]) == ("stopped", "Call", "unknown"), row
    assert row["request"] == "child-1"
    assert claims() == 1, "an unknown outcome retains its claim"
    unknown = inventory()
    assert unknown["nested/inst.journal"] == (d / "inst.journal").read_bytes()
    assert not any(name.endswith("/" + CHILD) for name in unknown)
    assert unknown["nested/child-child-1.events"] == saved["child-child-1.events"]
    assert machine_started() == 1
    for _ in range(2):
        output, again = queue(3)
        assert (output, again) == (first, row), (output, again)
        assert inventory() == unknown, "a repeated unknown pass changed the instance"
        assert claims() == 1
    print("PASS unknown child: rc 3, stopped/unknown, claim retained, second pass byte stable")

    # Restoring the exact child publication lets the queue deliver the saved reply.
    # The leaf is read, not started again.
    (d / CHILD).write_bytes(saved[CHILD])
    before = (d / "inst.journal").read_bytes()
    completed, row = queue(0)
    assert (row["status"], row["state"], row["reason"]) == ("completed", "Done", "answer"), row
    assert (d / CHILD).read_bytes() == saved[CHILD]
    assert (d / "child-child-1.events").read_bytes() == saved["child-child-1.events"]
    assert machine_started() == 1
    settled = (d / "inst.journal").read_bytes()
    assert settled.startswith(before) and settled.count(b"admit child-1") == 1, settled
    done = [line for line in settled.splitlines() if line.startswith(b"resolved child-1 ")]
    assert len(done) == 1 and done[0] == f"resolved child-1 applied {value + 1} child=child-1".encode(), done
    assert data()["open_requests"] == [] and data()["state"]["state"] == "Done"
    assert claims() == 0, "a completed item releases its claim"
    final = inventory()
    for _ in range(2):
        output, again = queue(0)
        assert output == completed and inventory() == final and claims() == 0, output
    print("PASS restored child snapshot resumes to Done with no repeat; replay byte stable")


if __name__ == "__main__":
    assert len(sys.argv) == 2, "usage: nested.py /absolute/path/to/alula"
    with tempfile.TemporaryDirectory() as tmp:
        proof(Path(sys.argv[1]).resolve(strict=True), Path(tmp))
