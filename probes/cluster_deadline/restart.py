"""Linux Cluster timer proof. Arguments: PROBE KIT NEW_EVIDENCE_DIRECTORY."""
import hashlib
import json
from pathlib import Path
import signal
import subprocess
import sys
import time

binary, kit, work = map(lambda arg: Path(arg).resolve(), sys.argv[1:])
work.mkdir(mode=0o700)
profile = work / "profile"
profile.mkdir()
mark = work / "mark"


def command(mode):
    return [binary, "timer", profile, mode, kit, mark]


def interrupt(mode, barrier):
    with (work / f"{mode}.log").open("wb") as log:
        proc = subprocess.Popen(command(mode), stdout=log, stderr=subprocess.STDOUT)
        try:
            end = time.monotonic() + 30
            while not barrier.exists():
                if proc.poll() is not None or time.monotonic() >= end:
                    raise RuntimeError(f"{mode} did not reach barrier, see {log.name}")
                time.sleep(0.01)
            assert barrier.stat().st_size > 0
            proc.kill()
            assert proc.wait(timeout=5) == -signal.SIGKILL
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)


def entries():
    return {f.parent.name: f.read_bytes() for f in profile.glob("entry-*/record")}


def row(data):
    digest, body = data.split(b":", 1)
    record = json.loads(body)
    key = f"entry-{record['receipt']['position']}|".encode()
    assert hashlib.sha256(key + body).hexdigest().encode() == digest
    return record


interrupt("arm", mark)
opened = entries()
assert set(opened) == {"entry-1"}
first = row(opened["entry-1"])
assert first["due"] == 1800000000123
assert first["timer_id"] == mark.read_text() == "due/" + first["receipt"]["address"]
print("PASS SIGKILL after arm", first["timer_id"], first["due"])
interrupt("fire", mark.with_suffix(".fire"))
fired = entries()
assert set(fired) == {"entry-1", "entry-2"} and fired["entry-1"] == opened["entry-1"]
second = row(fired["entry-2"])
assert second["observed"] == first["due"]
assert second["event"]["id"] == first["timer_id"]
assert second["receipt"]["state"] == "Expiring"
assert second["receipt"] == json.loads(mark.with_suffix(".fire").read_bytes())
print("PASS SIGKILL after fire", second["receipt"]["state"])
result = subprocess.run(command("recover"), check=True, stdout=subprocess.PIPE, timeout=30)
(work / "recover.log").write_bytes(result.stdout)
assert b"PASS durable deadline" in result.stdout
final = entries()
assert all(final[name] == data for name, data in fired.items())
assert len(final) == 4
assert sum(row(data)["event"]["kind"] == "timer" for data in final.values()) == 1
third = row(final["entry-3"])
assert len({record["epoch"] for record in (first, second, third)}) == 3
assert third["event"]["host_due"] == third["due"] == first["due"]
assert third["timer_id"] != first["timer_id"]
assert row(final["entry-4"])["receipt"]["state"] == "Done"
print(result.stdout.decode().strip())
print("PASS four entries, one timer event, original receipt unchanged, answer wins on second instance")
