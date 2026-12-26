"""Run Pilot's own isolated test and check that path replacement fails closed."""
import runpy
import sys
import tempfile
from pathlib import Path

test = Path(sys.argv[1]).resolve(strict=True)
with tempfile.TemporaryDirectory() as tmp:
    sys.argv = [str(test), str(Path(tmp) / "run")]
    state = runpy.run_path(str(test))
    db, log, tokens = (state[name] for name in ("db", "log", "tokens"))
    db.commit()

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
