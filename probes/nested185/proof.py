"""Exercise real local-v1 snapshots. No fixture edits in the checkout."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def proof(cli, root):
    def run(*args, rc=0):
        p = subprocess.run([cli, *args], cwd=root, capture_output=True, timeout=30)
        assert p.returncode == rc, (args, p.returncode, p.stdout, p.stderr)
        return p.stdout

    def prepare(key, rc=0):
        run("prepare", "parent.alula.md", "--id", key, "--registry", "registry.md",
            "--config", "executor.toml", "--input", "input.json", rc=rc)
        return root / ".alula" / key

    def ready(key):
        d = prepare(key)
        assert b"child ready child-1" in run("resume", key, "--yield-child", rc=3)
        return d

    def one(d):
        events = (d / "child-child-1.events").read_bytes()
        assert sum(json.loads(x)["event"]["code"] == "machine_started"
                   for x in events.splitlines()) == 1
        assert (d / "inst.journal").read_bytes().splitlines().count(b"admit child-1") == 1
        return events

    def finish(d):
        before = one(d)
        out = run("resume", d.name)
        assert out.splitlines()[-2:] == [b"finished Done", b"2"]
        assert run("resume", d.name) == out
        assert one(d) == before

    for f in Path(__file__).parent.iterdir():
        if f.name.endswith((".md", ".toml", ".json")):
            shutil.copyfile(f, root / f.name)
    source = root / "child.alula.md"
    initial = source.read_bytes()
    d = ready("restart")
    source.write_bytes(initial.replace(b"+ 1", b"+ 3"))
    prepare("restart", rc=1)
    source.unlink()
    finish(d)
    source.write_bytes(initial)
    # Model interruption after the child snapshot, before parent settlement.
    d = ready("lost")
    journal = d / "inst.journal"
    journal.write_bytes(journal.read_bytes().split(b"done child-1 ")[0])
    finish(d)
    assert b"resolved child-1 " in journal.read_bytes()
    for key in ("foreign", "torn", "missing"):
        d = ready(key)
        child = d / "child-child-1.snapshot"
        if key == "foreign":
            shutil.copyfile(root / ".alula/restart" / child.name, child)
        elif key == "torn":
            child.write_bytes(child.read_bytes()[:-1])
        else:
            child.unlink()
        before = one(d)
        assert b"unknown child-1" in run("resume", key, rc=3)
        assert one(d) == before
    d = prepare("tamper")
    config = d / "executor.toml"
    config.write_bytes(config.read_bytes() + b"\n")
    run("resume", "tamper", rc=1)
    assert not (d / "inst.journal").exists()
    parent = root / "parent.alula.md"
    original = parent.read_text(encoding="utf-8")
    gated = original.replace("| kid | child |", "| owner | owner | free_input | \u2014 | \u2014 | \u2014 | proceed | \u2014 |\n| kid | child |")
    gated = gated.replace("Initial state: Call", "Initial state: Wait")
    gated = gated.replace("### Call", """### Wait \u2014 appeal
- Party: owner

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(proceed) | | | Call |

### Call""")
    parent.write_text(gated, encoding="utf-8")
    (root / "event.json").write_bytes(b"{}")
    d = prepare("gate")
    assert b"pending Wait" in run("resume", d.name, rc=3)
    pin = hashlib.sha256((d / "inst.snapshot").read_bytes()).hexdigest()
    cmd = ["resume", d.name, "--signal", "proceed", "event.json", "--snapshot", pin]
    assert b"child ready" in run(*cmd, "--yield-child", rc=3)
    snapshot = (d / "inst.snapshot").read_bytes()
    run(*cmd, rc=1)
    assert (d / "inst.snapshot").read_bytes() == snapshot
    finish(d)
    parent.write_text(original, encoding="utf-8")
    (root / "executor.toml").write_text('leaf_child = "../child.alula.md"\n')
    assert not prepare("outside", rc=1).exists()
    print("nested185 PASS")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        proof(Path(sys.argv[1]).resolve(), Path(tmp))
