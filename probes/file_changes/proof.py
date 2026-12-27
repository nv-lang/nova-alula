"""Check native file mutations under durable admission in a disposable root."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
with tempfile.TemporaryDirectory() as tmp:
    parent = Path(tmp)
    root, ledger = parent / "granted", parent / "ledger"
    root.mkdir()
    ledger.mkdir()
    outside = parent / "outside"
    outside.write_bytes(b"untouched")

    def edit(key, op, name, arg="", lose=False):
        return subprocess.check_output(
            [binary, root.as_posix(), ledger.as_posix(), key, op, name, arg, "lose" if lose else "normal"],
            timeout=5, text=True,
        ).strip()

    for name in ("../outside", "sub/child", str(outside), "."):
        assert edit("invalid", "write", name, "bad") == "refused"
    alias = root / "alias"
    alias.symlink_to(outside)
    for op, arg in (("write", "bad"), ("move", "other"), ("delete", "")):
        assert edit(f"symlink-{op}", op, "alias", arg) == "refused"
    assert outside.read_bytes() == b"untouched" and alias.is_symlink()

    assert edit("write1", "write", "one", "first") == "done"
    assert edit("write2", "write", "one", "second") == "done"
    assert edit("write1", "write", "one", "first") == "done"
    assert (root / "one").read_bytes() == b"second"
    assert edit("write1", "write", "one", "wrong") == "conflict"

    assert edit("move1", "move", "one", "two", lose=True) == "unknown"
    assert not (root / "one").exists() and (root / "two").read_bytes() == b"second"
    assert edit("write3", "write", "one", "new source") == "done"
    assert edit("move1", "move", "one", "two") == "unknown"
    assert (root / "one").read_bytes() == b"new source" and (root / "two").read_bytes() == b"second"

    assert edit("delete1", "delete", "two", lose=True) == "unknown"
    assert not (root / "two").exists()
    assert edit("write4", "write", "two", "replacement") == "done"
    assert edit("delete1", "delete", "two") == "unknown"
    assert (root / "two").read_bytes() == b"replacement"
    if os.name == "nt":
        for invalid in ("nul", "com1", "lpt9", "UPPER"):
            assert edit("invalid-win", "write", invalid, "bad") == "refused"
        assert (root / ".deleted-delete1").read_bytes() == b"second"
    assert edit("delete2", "delete", "two") == "done"
    assert not (root / "two").exists()
    assert not (root / ".deleted-delete2").exists()
    print("PASS confined mutation, durable replay, lost move/delete receipts, no repeated effect")
