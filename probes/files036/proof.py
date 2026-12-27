"""Exercise the standard Linux Files binding using real CLI instances."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve(strict=True)
fixture = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    root, authority = home / "files", home / "authority"
    root.mkdir()
    authority.mkdir()
    (home / "input").write_text("{}")
    (root / "one").write_text("012345")
    outside = home / "outside"
    outside.write_text("protected")
    (root / "link").symlink_to(outside)
    (root / "three").write_text("extra")
    calls = [
        ("ReadIt", dict(name="one", offset=1, limit=3)),
        ("WriteIt", dict(name="one", text="new content")),
        ("MoveIt", dict(name="one", target="two")),
        ("DeleteIt", dict(name="two")),
        ("WriteIt", dict(name="link", text="deny")),
        ("ExistsIt", dict(name="one")), ("ExistsIt", dict(name="missing")),
        ("ExistsIt", dict(name="link")),
        ("ListIt", dict(names=["three", "missing", "one"])),
        ("ListIt", dict(names=["one", "one"])),
        ("ListIt", dict(names=[f"file{i}" for i in range(129)])),
        ("ReadIt", dict(name="one", offset=4294967295, limit=1)),

    ]
    grant = json.dumps(dict(root=root.as_posix(), calls=[dict(op=op, fields=fields) for op, fields in calls]))
    (authority / "files.json").write_text(grant)
    (home / "cfg").write_text(
        f'files_authority = "{authority.as_posix()}"\n'
        f'files_grant_sha256 = "{hashlib.sha256(grant.encode()).hexdigest()}"\n'
    )

    def call(args, expected):
        p = subprocess.run([cli, *args], cwd=home, capture_output=True, timeout=8)
        if p.returncode != expected:
            raise RuntimeError((p.returncode, p.stdout, p.stderr))
        return p.stdout

    machine = (fixture / "files.alula.md").read_text()
    original = 'FilesCall.ReadIt { name: "one", offset: 1, limit: 3 }'

    def run(op, fields, rc=0):
        expr = f"FilesCall.{op} {{ " + ", ".join(f"{key}: {json.dumps(value)}"
                                                 for key, value in fields.items()) + " }"
        (home / "files.alula.md").write_text(machine.replace(original, expr))
        return call(["start", "files.alula.md", "--registry", fixture / "registry.md",
                     "--config", "cfg", "--input", "input"], rc)

    read = run(*calls[0])
    assert read.splitlines()[-1].endswith(b":313233"), read
    exists = run(*calls[5])
    assert exists.splitlines()[-1] == b"true", exists
    absent = run(*calls[6])
    assert absent.splitlines()[-1] == b"false", absent
    run(*calls[7], rc=1)
    listing = run(*calls[8])
    assert listing.splitlines()[-1] == b"three:one", listing
    run(*calls[9], rc=1)
    run(*calls[10], rc=1)
    assert run(*calls[11]).splitlines()[-1].endswith(b":")
    run(*calls[1])
    assert (root / "one").read_text() == "new content"
    moved = run(*calls[2])
    assert not (root / "one").exists() and (root / "two").read_text() == "new content"
    deleted = run(*calls[3])
    (root / "two").write_text("replacement")
    (root / "three").unlink()
    (root / "missing").write_text("new")
    for result in (read, moved, deleted, exists, absent, listing):
        instance = result.splitlines()[0].split()[1].decode()
        assert call(["resume", instance], 0) == result
    assert (root / "two").read_text() == "replacement"
    run(*calls[4], rc=1)
    run("WriteIt", dict(name="one", text="different"), rc=1)
    assert outside.read_text() == "protected" and not (root / "one").exists()

    (authority / "files.json").write_text(grant + "\n")
    run(*calls[1], rc=1)
    assert not (root / "one").exists()
    print("PASS all six Files operations, list limit, pinned grant, and observed data replay")
