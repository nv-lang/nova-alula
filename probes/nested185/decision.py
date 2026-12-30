"""Offline independent review. The test substitutes a trusted log exporter."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def digest(b):
    return sha256(b).hexdigest()


def proof(cli, root, verdict, loop=False):
    def run(*args, rc=0):
        proc = subprocess.run([cli, *args], cwd=root, capture_output=True, timeout=30)
        assert proc.returncode == rc, (args, proc.returncode, proc.stdout, proc.stderr)
        return proc.stdout

    def write(path, obj):
        path.write_text(json.dumps(obj), encoding="utf-8")

    for name in ("review.alula.md", "child.alula.md", "registry.md"):
        shutil.copyfile(Path(__file__).with_name(name), root / name)
    if loop:
        fixture = root / "review.alula.md"
        machine = fixture.read_text(encoding="utf-8").replace("| !verdict |  | No |", "| !verdict |  | same |")
        machine = "\n".join(line for line in machine.splitlines()
                            if not line.startswith(("### No ", "| No |")))
        fixture.write_text(machine + "\n", encoding="utf-8")
    folder = root / ".alula" / "test"
    source = root / "inbox"
    source.mkdir(mode=0o700)
    reports = [root / "one", root / "two"]
    reports[0].write_bytes(b"pass\n")
    reports[1].write_bytes(b"\0\xff")
    candidate = "a" * 40
    evidence = digest("".join(digest(x.read_bytes()) for x in reports).encode())
    policy = dict(version=1, owner="owner", reviewer="other", after=7, state="Review",
                  source=str(source), instance=str(folder), signal="decide",
                  candidate="candidate", evidence="evidence", reported="",
                  reports=list(map(str, reports)), required={"output": 2},
                  output={"approved": "decision"})
    write(root / "input", dict(value=1, evidence=evidence, candidate=candidate))
    config = root / "config"
    config.write_text('leaf_child = "child.alula.md"\nreview = ' + json.dumps(policy) + "\n")
    run("prepare", "review.alula.md", "--id", "test", "--registry", "registry.md",
        "--config", "config", "--input", "input")
    assert b"pending Review" in run("resume", "test", rc=3)
    snapshot = folder / "inst.snapshot"
    before = snapshot.read_bytes()
    pin = digest(before)
    cmd = ["resume", "test", "--decision", "8", "--snapshot", pin]
    write(root / "fake", dict(approved=True))
    run("resume", "test", "--signal", "decide", "fake", "--snapshot", pin, rc=1)
    run(*cmd, rc=1)
    event = source / "8.json"
    text = f"ALULA_{verdict} {candidate} {evidence} {pin}"
    item = dict(seq=8, threadId="owner", type="client/turn/requested",
                data=dict(source="tell", senderThreadId="other",
                          input=[dict(type="text", text=text)]))

    def publish(data):
        event.unlink(missing_ok=True)
        write(event, data)
        event.chmod(0o400)

    for path, replacement in [
            ("seq", 7), ("threadId", "foreign"), ("type", "other"),
            ("data.source", "user"), ("data.senderThreadId", "owner"),
            ("data.input", []), ("data.input", item["data"]["input"] * 2),
            ("data.input.0.text", text[:-1]), ("data.input.0.text", text + " extra"),
            ("data.input.0.text", text.replace(candidate, "b" * 40)),
            ("data.input.0.text", text.replace(evidence, "f" * 64))]:
        changed = copy.deepcopy(item)
        target = changed
        *parts, field = path.split(".")
        for part in parts:
            target = target[int(part) if part.isdigit() else part]
        target[field] = replacement
        publish(changed)
        run(*cmd, rc=1)
        assert snapshot.read_bytes() == before
    publish(item)
    event.chmod(0o600)
    run(*cmd, rc=1)
    event.chmod(0o400)
    reports[0].write_bytes(b"PASS\n")
    run(*cmd, rc=1)
    reports[0].write_bytes(b"pass\n")
    assert snapshot.read_bytes() == before
    if loop:
        assert b"pending Review" in run(*cmd, rc=3)
        new_pin = digest(snapshot.read_bytes())
        assert new_pin != pin
        item["data"]["input"][0]["text"] = f"ALULA_ACCEPT {candidate} {evidence} {new_pin}"
        publish(item)
        before_events = (folder / "inst.events").read_bytes()
        run(*cmd[:-1], new_pin, rc=1)
        assert digest(snapshot.read_bytes()) == new_pin
        assert (folder / "inst.events").read_bytes() == before_events
        data = json.loads(json.loads(snapshot.read_bytes())["data"])
        assert data["state"]["state"] == "Review"
        assert len(data["seen_events"]) == 1
        print("PASS conflicting sequence after restart")
        return
    output = run(*cmd)
    assert (b"finished Yes" if verdict == "ACCEPT" else b"finished No") in output, output
    after = snapshot.read_bytes()
    seen = json.loads(json.loads(after)["data"])["seen_events"]
    assert len(seen) == 1 and seen[0]["fingerprint"] == digest(event.read_bytes()), seen
    run(*cmd, rc=1)
    assert snapshot.read_bytes() == after
    assert run("resume", "test") == output
    assert (folder / "inst.journal").read_bytes().count(b"admit child-1\n") == 1
    print("PASS", verdict)


if __name__ == "__main__":
    for outcome in ("ACCEPT", "REJECT"):
        with tempfile.TemporaryDirectory() as tmp:
            proof(Path(sys.argv[1]).resolve(), Path(tmp), outcome)
    with tempfile.TemporaryDirectory() as tmp:
        proof(Path(sys.argv[1]).resolve(), Path(tmp), "REJECT", loop=True)
