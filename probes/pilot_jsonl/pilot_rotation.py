"""Run Pilot's own isolated test and check that path replacement fails closed."""
import json
import os
import runpy
import signal
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("x", encoding="utf-8") as output:
        json.dump(value, output)
        output.flush()
        os.fsync(output.fileno())
    temporary.replace(path)
    sync_directory(path.parent)


def archive_identity(archive):
    info = archive.stat(follow_symlinks=False)
    return [info.st_dev, info.st_ino, info.st_size]


def cleanup_from_disk(pin):
    # The fixture producer owns the private directory and serializes rotation.
    sealed = json.loads(pin.read_bytes())
    manifest = sealed["manifest"]
    archive = pin.parent / manifest["archive"]
    ack = archive.with_name(archive.name + ".drained")
    try:
        acknowledged = json.loads(ack.read_bytes())
        identity = archive_identity(archive)
    except FileNotFoundError:
        return False
    if acknowledged != manifest or identity != sealed["identity"]:
        return False
    archive.unlink()
    sync_directory(archive.parent)
    return True


if len(sys.argv) == 3 and sys.argv[1] == "--cleanup":
    sys.exit(0 if cleanup_from_disk(Path(sys.argv[2])) else 3)


test = Path(sys.argv[1]).resolve(strict=True)
with tempfile.TemporaryDirectory() as tmp:
    sys.argv = [str(test), str(Path(tmp) / "run")]
    state = runpy.run_path(str(test))
    db, log, tokens = (state[name] for name in ("db", "log", "tokens"))
    db.commit()
    db_path = Path(tmp) / "usage.sqlite"
    persistent = sqlite3.connect(db_path)
    db.backup(persistent)
    db.close()
    db = persistent

    def snapshot():
        return tuple(db.execute("SELECT * FROM cursor ORDER BY file")), tuple(
            db.execute("SELECT * FROM usage ORDER BY source,event"))

    committed = snapshot()
    log.rename(log.with_name(log.name + ".sealed-test"))
    log.write_text(state["event"]("21:01:00", 9) * 4)
    try:
        with db:
            tokens.codex(db, log)
    except ValueError as error:
        if str(error) != "JSONL source rotated or truncated":
            raise
    else:
        raise RuntimeError("replacement file was accepted")
    if snapshot() != committed:
        raise RuntimeError("rotation altered committed usage or cursor")
    print("PASS same path with longer replacement, no cursor or usage change")

    archive = log.with_name(log.name + ".sealed-test")
    with archive.open("a") as stream:
        stream.write(state["event"]("21:00:01", 4))
        stream.write(state["event"]("21:00:02", 5).rstrip("\n"))
    log.write_text(state["event"]("21:01:00", 7))
    try:
        tokens.rotate_codex(db, log, archive, archive.stat().st_size)
    except ValueError as error:
        if str(error) != "archive has uncommitted tail":
            raise
    else:
        raise RuntimeError("unterminated archive accepted")
    if snapshot() != committed:
        raise RuntimeError("failed rotation did not roll back archive records")

    with archive.open("ab") as stream:
        stream.write(b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    size = archive.stat().st_size
    notice = log.with_name(log.name + ".rotation")
    manifest = {"archive": archive.name, "bytes": size}
    pin = archive.with_name(archive.name + ".producer")
    publish_json(pin, {"manifest": manifest, "identity": archive_identity(archive)})
    publish_json(notice, manifest)
    ack = log.with_name(archive.name + ".drained")

    def cleanup_archive():
        result = subprocess.run(
            [sys.executable, "-I", __file__, "--cleanup", str(pin)], timeout=5
        )
        if result.returncode not in (0, 3):
            result.check_returncode()
        return result.returncode == 0

    retained = archive.with_suffix(".retained")
    archive.rename(retained)
    stamp = retained.stat()
    archive.write_bytes(retained.read_bytes())
    os.utime(archive, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    try:
        tokens.account_codex(db, log)
    except ValueError as error:
        if str(error) != "rotation identity mismatch":
            raise
    else:
        raise RuntimeError("an equal-size, equal-content replacement archive was accepted")
    if ack.exists() or snapshot() != committed:
        raise RuntimeError("the replaced archive changed accounting or received acknowledgement")
    retained.replace(archive)
    print("PASS archive replacement with identical bytes and mtime is rejected")
    db.close()
    pid = os.fork()
    if pid == 0:
        try:
            with sqlite3.connect(db_path) as child_db:
                with patch("tempfile.NamedTemporaryFile", side_effect=lambda **_: signal.raise_signal(signal.SIGSTOP)):
                    tokens.account_codex(child_db, log)
        finally:
            os._exit(1)
    _, stopped = os.waitpid(pid, os.WUNTRACED)
    if not os.WIFSTOPPED(stopped) or os.WSTOPSIG(stopped) != signal.SIGSTOP:
        raise RuntimeError("reader failed to reach the pre-acknowledgement barrier")
    os.kill(pid, signal.SIGKILL)
    _, killed = os.waitpid(pid, 0)
    if not os.WIFSIGNALED(killed) or os.WTERMSIG(killed) != signal.SIGKILL:
        raise RuntimeError("reader did not die at the barrier")
    db = sqlite3.connect(db_path)
    if ack.exists() or not archive.exists() or db.execute("SELECT sum(total) FROM usage").fetchone() != (65,):
        raise RuntimeError("crash must leave the archive and committed accounting without acknowledgement")
    after_crash = snapshot()
    if cleanup_archive() or not archive.exists():
        raise RuntimeError("the producer deleted an unacknowledged archive")

    ack.mkdir()
    try:
        tokens.account_codex(db, log)
    except OSError:
        pass
    else:
        raise RuntimeError("expected acknowledgement publication failure")
    if not archive.exists() or db.execute("SELECT sum(total) FROM usage").fetchone() != (65,):
        raise RuntimeError("archive accounting must commit before acknowledgement")
    if snapshot() != after_crash:
        raise RuntimeError("failed acknowledgement changed committed usage or cursor")
    ack.rmdir()
    db.close()
    db = sqlite3.connect(db_path)
    tokens.account_codex(db, log)
    if json.loads(ack.read_text()) != manifest:
        raise RuntimeError("missing acknowledgement")
    valid_ack = ack.read_bytes()
    ack.write_text(json.dumps({"archive": archive.name, "bytes": size + 1}))
    if cleanup_archive() or not archive.exists():
        raise RuntimeError("the producer deleted an archive after a mismatched acknowledgement")
    ack.write_bytes(valid_ack)
    archive.rename(retained)
    archive.write_bytes(retained.read_bytes())
    if cleanup_archive() or not archive.exists():
        raise RuntimeError("the producer used a valid receipt to delete a replacement archive")
    retained.replace(archive)
    if not cleanup_archive() or archive.exists():
        raise RuntimeError("the producer did not delete the correctly acknowledged archive")
    print("PASS restarted producer deletes only the original archive with a matching acknowledgement")
    db.close()
    db = sqlite3.connect(db_path)
    tokens.account_codex(db, log)
    if db.execute("SELECT sum(total) FROM usage").fetchone() != (87,):
        raise RuntimeError("new generation not accounted exactly once")
    print("PASS archive accounting commits before acknowledgement, restart replays receipt")

    settled = snapshot()
    ack_bytes = ack.read_bytes()
    publish_json(notice, {"archive": archive.name, "bytes": size + 1})
    try:
        tokens.account_codex(db, log)
    except ValueError as error:
        if str(error) != "archive receipt conflict":
            raise
    else:
        raise RuntimeError("an existing receipt accepted a different seal")
    if snapshot() != settled or ack.read_bytes() != ack_bytes:
        raise RuntimeError("a conflicting seal changed accounting or acknowledgement")
    print("PASS a conflicting seal cannot reuse or replace the acknowledgement")
    db.close()
