"""Prove both orders of revocation, then restart across lost provider result."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event

from broker_gate import change_right, dispatch, initialize, receipt


def forbidden(*_):
    raise AssertionError("a second provider launch was attempted")


def child(path):
    # The local provider leaves one durable marker per call.
    return subprocess.Popen([sys.executable, "-I", "-c",
        "import os,sys; f=open(sys.argv[1],'ab');f.write(b'x');f.flush();os.fsync(f.fileno());f.close()", path])


def wait(proc):
    if proc.wait(timeout=5) != 0:
        raise RuntimeError("local provider failed")
    return "verified"


if len(sys.argv) > 1:
    db, marker = sys.argv[1:]
    def lost(proc):
        wait(proc)
        import os
        os._exit(90)
    dispatch(db, "crash", "body", lambda: child(marker), lost)
    raise AssertionError("test process should have terminated")


with tempfile.TemporaryDirectory() as tmp:
    db, marker = Path(tmp) / "broker.sqlite", Path(tmp) / "effects"
    initialize(db)

    def withdrawal_first():
        change_right(db, False)
        # Regrant must not revive an admission from the previous epoch.
        change_right(db, True)

    assert dispatch(db, "revoked", "body", forbidden, forbidden, withdrawal_first) == ("refused", None)
    assert receipt(db, "revoked", "body") == ("refused", None)
    assert not marker.exists()

    handed_off = Event()
    revoked = Event()

    def after_launch(proc):
        handed_off.set()
        if not revoked.wait(5):
            raise RuntimeError("revocation blocked during provider wait")
        return wait(proc)

    def launch_under_guard():
        contender = sqlite3.connect(db, isolation_level=None, timeout=0)
        try:
            try:
                contender.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as error:
                if error.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                    raise
            else:
                raise RuntimeError("another authority writer entered during handoff")
        finally:
            contender.close()
        return child(marker)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(dispatch, db, "started", "body", launch_under_guard, after_launch)
        assert handed_off.wait(5)
        change_right(db, False)
        revoked.set()
        assert future.result(timeout=5) == ("applied", "verified")
    assert dispatch(db, "started", "body", forbidden, forbidden) == ("applied", "verified")
    assert dispatch(db, "started", "changed", forbidden, forbidden) == ("conflict", None)
    assert dispatch(db, "while-off", "body", forbidden, forbidden) == ("refused", None)
    assert marker.read_bytes() == b"x"

    change_right(db, True)
    p = subprocess.run([sys.executable, __file__, db, marker], timeout=10)
    assert p.returncode == 90
    initialize(db)
    assert receipt(db, "crash", "body") == ("pending", None)
    assert dispatch(db, "crash", "body", forbidden, forbidden) == ("pending", None)
    assert marker.read_bytes() == b"xx"
    print("PASS revoke-first, launch-first, epoch change, durable broker crash, zero repeats")
