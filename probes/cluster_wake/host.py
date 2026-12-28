"""Linux integration runner for the disposable wake TEST HOST.

Arguments: PROBE KIT NEW_CASE_DIRECTORY PLAN
Every child process runs under an explicit timeout and is killed on expiry.
"""
import hashlib
import json
import re
from pathlib import Path
import signal
import subprocess
import sys
import time

binary, kit, work = (Path(arg).resolve() for arg in sys.argv[1:4])
plan = sys.argv[4]
work.mkdir(mode=0o700)
profile = work / "profile"
profile.mkdir()
mark = work / "mark"
DELAY_MS = 6000
BOUND_S = 60


def command(mode, *extra):
    # Only arm takes a delay; the restarts must learn the due time from the journal.
    assert mode == "arm" or all(not str(piece).isdigit() for piece in extra)
    return [binary, mode, profile, kit, mark, *extra]


def spawn(*argv):
    log = (work / f"{argv[0]}.log").open("wb")
    proc = subprocess.Popen(command(*argv), stdout=log, stderr=subprocess.STDOUT)
    return proc, log


def finish(proc, log, name, timeout):
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
        raise SystemExit(f"{name}: exceeded {timeout}s bound, see {log.name}")
    finally:
        log.close()
    text = (work / f"{name}.log").read_text()
    if code != 0:
        raise SystemExit(f"{name}: exit {code}\n{text}")
    return text


def entries():
    return {f.parent.name: f.read_bytes() for f in profile.glob("entry-*/record")}


def row(data):
    digest, body = data.split(b":", 1)
    record = json.loads(body)
    key = f"entry-{record['receipt']['position']}|".encode()
    assert hashlib.sha256(key + body).hexdigest().encode() == digest
    return record


# Process A: arm, then SIGKILL once the marker exists and before the due time.
proc, log = spawn("arm", str(DELAY_MS))
killed = None
try:
    end = time.monotonic() + BOUND_S
    while not mark.exists():
        if proc.poll() is not None or time.monotonic() >= end:
            raise SystemExit(f"arm did not reach the marker, see {log.name}")
        time.sleep(0.005)
    assert "TEST HOST armed due=" in mark.read_text()
    killed = time.time() * 1000
    proc.kill()
    assert proc.wait(timeout=5) == -signal.SIGKILL
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait(timeout=5)
    log.close()
armed = entries()
assert set(armed) == {"entry-1"}, sorted(armed)
first = row(armed["entry-1"])
due = first["due"]
assert due - killed > 300, (due, killed)
assert first["timer_id"] == f"due/{first['receipt']['address']}"
assert first["receipt"]["state"] == "Running" and first["receipt"]["instance"] == "call"
print(f"PASS SIGKILL before due: plan={plan} lead_ms={due - killed:.0f} due={due}")

# Process B: restart with the wall clock only, sleeps, fires or finds the wait closed.
assert due - time.time() * 1000 > 300, "restart came too late"
text = finish(*spawn("wake", plan), "wake", BOUND_S)
receipt = mark.with_suffix(".wake").read_text()
assert f"PASS wake host: plan={plan} " in text, text
if plan == "expire":
    # The restarted host must have asked before the due time and been refused.
    early = int(re.search(r"PASS wake host: plan=expire lag=\d+ early=(\d+)", text)[1])
    assert early >= 1, text
print(text.strip())

# Process C: restart again, the timer is gone and the original is not rewritten.
text = finish(*spawn("audit", plan), "audit", BOUND_S)
assert f"PASS audit host: plan={plan} " in text, text
print(text.strip())

final = entries()
assert all(final[name] == data for name, data in armed.items())
records = [row(data) for data in final.values()]
# The audit process writes an entry only after expiry; otherwise it only reads.
epochs = len({record["epoch"] for record in records})
assert epochs == (3 if plan == "expire" else 2), epochs
timers = [record for record in records if record["event"]["kind"] == "timer"]
states = [record["receipt"]["state"] for record in sorted(records, key=lambda record: record["receipt"]["position"])]
if plan == "expire":
    assert len(final) == 3 and len(timers) == 1
    assert states == ["Running", "Expiring", "Expired"], states
    fired = timers[0]
    assert fired["observed"] >= due and fired["observed"] - due < 20000
    assert fired["event"]["id"] == first["timer_id"] and fired["event"]["input"] == str(due)
    assert fired["receipt"] == json.loads(receipt)
    assert fired["epoch"] != first["epoch"]
else:
    assert not timers and receipt == ""
    assert states == (["Running", "Done"] if plan == "answer" else ["Running", "Cancelling", "Cancelled"]), states
    settled = sorted(records, key=lambda record: record["receipt"]["position"])[1]
    assert settled["observed"] < due
print(f"PASS case {plan}: entries={len(final)} timer_events={len(timers)} epochs={epochs} states={'>'.join(states)}")
