"""Run Pilot's own isolated test and check that path replacement fails closed."""
import json
import os
import runpy
import signal
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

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
    size = archive.stat().st_size
    notice = log.with_name(log.name + ".rotation")
    manifest = {"archive": archive.name, "bytes": size}
    notice.write_text(json.dumps(manifest))
    ack = log.with_name(archive.name + ".drained")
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
    archive.unlink()
    db.close()
    db = sqlite3.connect(db_path)
    tokens.account_codex(db, log)
    if db.execute("SELECT sum(total) FROM usage").fetchone() != (87,):
        raise RuntimeError("new generation not accounted exactly once")
    print("PASS archive accounting commits before acknowledgement, restart replays receipt")
    db.close()
