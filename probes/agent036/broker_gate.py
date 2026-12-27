"""Reference boundary for a private broker with a nonblocking launch handoff."""
from contextlib import contextmanager
import sqlite3


@contextmanager
def transaction(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    try:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def initialize(path):
    with transaction(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS authority(id INTEGER PRIMARY KEY, epoch INTEGER, enabled INTEGER)")
        db.execute("INSERT OR IGNORE INTO authority VALUES(1,1,1)")
        db.execute("""CREATE TABLE IF NOT EXISTS delivery(
            key TEXT PRIMARY KEY, digest TEXT NOT NULL, state TEXT NOT NULL, answer TEXT)""")


def change_right(path, enabled):
    with transaction(path) as db:
        db.execute("UPDATE authority SET epoch=epoch+1, enabled=? WHERE id=1", (int(enabled),))


def receipt(path, key, digest):
    with transaction(path) as db:
        row = db.execute("SELECT digest,state,answer FROM delivery WHERE key=?", (key,)).fetchone()
        return classify(row, digest)


def classify(row, digest):
    if row is None:
        return "missing", None
    if row[0] != digest:
        return "conflict", None
    return row[1], row[2]


def dispatch(path, key, digest, launch, wait, before_handoff=lambda: None):
    """Call launch only under the authority transaction; wait outside it.

    launch hands the request to the OS and returns a local handle promptly.
    wait returns a validated result, or raises when the outcome is uncertain.
    This reference gate does not supply provider authentication.
    """
    with transaction(path) as db:
        row = db.execute("SELECT digest,state,answer FROM delivery WHERE key=?", (key,)).fetchone()
        if row is not None:
            return classify(row, digest)
        epoch, enabled = db.execute("SELECT epoch,enabled FROM authority WHERE id=1").fetchone()
        state = "pending" if enabled else "refused"
        db.execute("INSERT INTO delivery VALUES(?,?,?,NULL)", (key, digest, state))
        if not enabled:
            return "refused", None

    before_handoff()
    with transaction(path) as db:
        current = db.execute("SELECT epoch,enabled FROM authority WHERE id=1").fetchone()
        if current != (epoch, 1):
            db.execute("UPDATE delivery SET state='refused' WHERE key=?", (key,))
            return "refused", None
        child = launch()

    answer = wait(child)
    with transaction(path) as db:
        db.execute("UPDATE delivery SET state='applied',answer=? WHERE key=?", (answer, key))
    return "applied", answer
