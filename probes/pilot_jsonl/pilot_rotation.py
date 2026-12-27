"""Run Pilot's own isolated test and check that path replacement fails closed."""
import runpy
import sqlite3
import sys
import tempfile
from pathlib import Path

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
    log.rename(log.with_suffix(".old"))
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

    archive = log.with_suffix(".old")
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
    tokens.rotate_codex(db, log, archive, size)
    if db.execute("SELECT sum(total) FROM usage").fetchone() != (65,):
        raise RuntimeError("archive records missing")
    archive.unlink()
    db.close()
    db = sqlite3.connect(db_path)
    tokens.rotate_codex(db, log, archive, size)
    for _ in range(2):
        with db:
            tokens.codex(db, log)
    if db.execute("SELECT sum(total) FROM usage").fetchone() != (87,):
        raise RuntimeError("new generation not accounted exactly once")
    print("PASS archive tail rolls back, sealed archive drains, saved receipt survives archive removal")
    db.close()
