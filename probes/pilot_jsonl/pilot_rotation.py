"""Run Pilot accounting and crash recovery on synthetic JSONL generations."""
import contextlib
import datetime as dt
import io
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


def crash_before_ack(tokens, db_path, log):
    pid = os.fork()
    if pid == 0:
        try:
            with sqlite3.connect(db_path) as child_db:
                with patch("tempfile.NamedTemporaryFile",
                           side_effect=lambda **_: signal.raise_signal(signal.SIGSTOP)):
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

    def check_accounting(offset, n):
        (file, consumed, prior), = db.execute("SELECT file,offset,prior FROM cursor")
        assert (file, consumed) == (str(log), offset)
        assert json.loads(prior) == dict(input_tokens=n * 10, cached_input_tokens=n * 8,
                                         output_tokens=n, total_tokens=n * 11)
        assert tuple(db.execute("SELECT * FROM cursor_identity")) == (
            (str(log), *archive_identity(log)[:2]),
        )
        assert db.execute(
            "SELECT sum(prompt),sum(cached),sum(completion),sum(total) "
            "FROM usage WHERE source='Codex'"
        ).fetchone() == (n * 10, n * 8, n, n * 11)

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

    def cleanup_archive(pin):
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
    crash_before_ack(tokens, db_path, log)
    db = sqlite3.connect(db_path)
    if ack.exists() or not archive.exists() or db.execute("SELECT sum(total) FROM usage").fetchone() != (65,):
        raise RuntimeError("crash must leave the archive and committed accounting without acknowledgement")
    check_accounting(0, 5)
    after_crash = snapshot()
    if cleanup_archive(pin) or not archive.exists():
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
    if cleanup_archive(pin) or not archive.exists():
        raise RuntimeError("the producer deleted an archive after a mismatched acknowledgement")
    ack.write_bytes(valid_ack)
    archive.rename(retained)
    archive.write_bytes(retained.read_bytes())
    if cleanup_archive(pin) or not archive.exists():
        raise RuntimeError("the producer used a valid receipt to delete a replacement archive")
    retained.replace(archive)
    if not cleanup_archive(pin) or archive.exists():
        raise RuntimeError("the producer did not delete the correctly acknowledged archive")
    print("PASS restarted producer deletes only the original archive with a matching acknowledgement")
    db.close()
    db = sqlite3.connect(db_path)
    tokens.account_codex(db, log)
    if db.execute("SELECT sum(total) FROM usage").fetchone() != (87,):
        raise RuntimeError("new generation not accounted exactly once")
    check_accounting(log.stat().st_size, 7)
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

    # Seal the second generation with the same byte count as the first.
    # This makes the archive name the only difference between the receipts.
    first_archive, first_ack = archive, ack
    archive = log.with_name(log.name + ".sealed-next")
    with log.open("ab") as stream:
        stream.write(state["event"]("21:01:01", 8).encode())
        padding = size - stream.tell()
        assert padding >= 3
        stream.write(b"{}" + b" " * (padding - 3) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    log.rename(archive)
    assert archive.stat().st_size == size
    complete = state["event"]("21:02:00", 10).encode().replace(b"\n", b"\r\n")
    tail = state["event"]("21:02:01", 12).encode()
    log.write_bytes(complete + tail[:-1])
    manifest = {"archive": archive.name, "bytes": size}
    pin = archive.with_name(archive.name + ".producer")
    identity = archive_identity(archive)
    publish_json(pin, {"manifest": manifest, "identity": identity})
    publish_json(notice, manifest)
    ack = archive.with_name(archive.name + ".drained")

    crash_before_ack(tokens, db_path, log)
    db = sqlite3.connect(db_path)
    check_accounting(0, 8)
    assert tuple(db.execute(
        "SELECT archive,bytes FROM drained_jsonl WHERE file=? ORDER BY archive",
        (str(log),),
    )) == ((str(archive), size), (str(first_archive), size))
    after_crash = snapshot()
    assert not ack.exists()
    assert not cleanup_archive(pin)
    ack.write_bytes(ack_bytes)
    assert not cleanup_archive(pin)
    assert archive_identity(archive) == identity
    assert snapshot() == after_crash

    tokens.account_codex(db, log)
    assert json.loads(ack.read_bytes()) == manifest
    assert first_ack.read_bytes() == ack_bytes
    check_accounting(len(complete), 10)
    assert cleanup_archive(pin)
    assert not archive.exists()

    # Retry after losing the acknowledgement and after the archive is gone.
    latest_ack = ack.read_bytes()
    ack.unlink()
    partial = snapshot()
    db.close()
    db = sqlite3.connect(db_path)
    tokens.account_codex(db, log)
    assert ack.read_bytes() == latest_ack
    assert snapshot() == partial

    with log.open("ab") as stream:
        stream.write(tail[-1:])
    tokens.account_codex(db, log)
    check_accounting(len(complete) + len(tail), 12)
    final = snapshot()
    tokens.account_codex(db, log)
    assert snapshot() == final
    assert db.execute("SELECT sum(total) FROM usage").fetchone() == (142,)

    with contextlib.redirect_stdout(io.StringIO()):
        tokens.report(db, log.parent, dt.datetime.fromisoformat("2026-01-01T22:00:00+00:00"))
    for name, periods in (
        ("hourly", ["2026-01-01 23:00", "2026-01-02 00:00"]),
        ("daily", ["2026-01-01", "2026-01-02"]),
    ):
        rows = (log.parent / f"{name}.tsv").read_text().splitlines()[1:]
        assert [row for row in rows if row.split("\t")[1] == "Codex"] == [
            f"{periods[0]}\tCodex\t10\t8\t1\t11",
            f"{periods[1]}\tCodex\t110\t88\t11\t121",
        ]
    db.close()
    print("PASS two rotations, stale acknowledgement rejected, latest receipt recovered, exact cursor and totals")
