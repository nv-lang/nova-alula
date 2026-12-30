"""Independent checks of frozen local-v1 bytes, including a completed timer."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve(strict=True)
kit = Path(__file__).resolve().parents[1] / "deadline"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def prepare(root, name, interval, instance):
    cwd = root / name
    cwd.mkdir()
    (cwd / "input").write_text(json.dumps(dict(interval=interval)))
    subprocess.run([cli, "prepare", kit / "deadline.alula.md", "--id", instance,
                    "--registry", kit / "registry.md", "--config", kit / "executor.toml",
                    "--input", "input"], check=True, timeout=30, cwd=cwd)
    return cwd / ".alula" / instance


def inspect(a, b, status, *options):
    p = subprocess.run([cli, "migration-evidence", a, b, *options],
                       capture_output=True, timeout=30)
    assert p.returncode == dict(gap=3, invalid=1, attested=0)[status], p
    result = json.loads(p.stdout)
    assert result["status"] == status and result["format"] == "alula-migration-evidence-v1"
    return result


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    a = prepare(root, "first", 1, "same-id")
    b = prepare(root, "next", 2, "same-id")
    foreign = prepare(root, "other", 2, "foreign-id")
    subprocess.run([cli, "resume", "same-id"], cwd=root / "first", check=True, timeout=30)
    boundary = inspect(a, b, "gap")["boundary"]
    assert boundary["instance"] == "same-id"
    for folder, side in ((a, boundary["from"]), (b, boundary["to"])):
        def digest(name):
            return sha((folder / name).read_bytes())
        contract = sha((digest("machine.alula.json") + digest("registry.md")).encode())
        identity = f"local-v1:same-id:{contract}:{digest('executor.toml')}:{digest('input.json')}"
        assert side["contract"] == contract and side["artifact"] == sha(identity.encode())
        trace = json.loads(json.loads((folder / "inst.snapshot").read_bytes())["data"])["trace"]
        assert side["trace_sha256"] == sha(trace.encode())
    inspect(a, a, "invalid")
    inspect(a, foreign, "invalid")
    journal = a / "inst.events"
    original = journal.read_bytes()
    lines = original.splitlines(keepends=True)
    step = json.loads((a / "inst.snapshot").read_bytes())["step"]
    assert len(lines) == boundary["from"]["position"] > step > 1
    assert step == boundary["from"]["step"]
    assert sha(original) == boundary["from"]["events_sha256"]
    assert sha((a / "inst.snapshot").read_bytes()) == boundary["from"]["snapshot_sha256"]
    for bad in (original[:-1], original + b"{", original + lines[1],
                original.replace(b"instance_pinned", b"unbound"),
                original.replace(b"machine_started", b"unknown"),
                original.replace(b'"trace":"t', b'"trace":"x', 1),
                original.replace(b'"step":1', b'"step":999999', 1)):
        assert bad != original
        journal.write_bytes(bad)
        inspect(a, b, "invalid")
        assert journal.read_bytes() == bad
    journal.write_bytes(original)
    for name in ("artifact", "registry.md", "input.json", "machine.alula.json", "executor.toml"):
        path = a / name
        data = path.read_bytes()
        path.write_bytes(data + b" ")
        inspect(a, b, "invalid")
        path.write_bytes(data)
    (a / "environment").symlink_to(a / "input.json")
    inspect(a, b, "invalid")
    (a / "environment").unlink()
    assert inspect(a, b, "gap")["boundary"] == boundary
    print("PASS journal, bundle, instance, completed timer, no tail repair")
