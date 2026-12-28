"""Independent CLI and journal checks for late recovery, replay and competing owners."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time


HERE = Path(__file__).resolve().parent
MACHINE = HERE / "deadline.alula.md"
REGISTRY = HERE / "registry.md"
REQUEST = "timer-1"
INTERVAL_MS = 2500
# A resume that finds the term in the future holds the lock and sleeps over it.
HOLD = 12
CONTENTION = b"instance unavailable or already owned"
STATE_FILES = ("inst.snapshot", "inst.journal", "inst.events")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def now_ms():
    return time.time_ns() // 1_000_000


class Probe:
    def __init__(self, cli, root):
        self.cli = cli
        self.root = root
        for name in ("executor.toml", "input.json"):
            (root / name).write_bytes((HERE / name).read_bytes())

    def invoke(self, *args, timeout=HOLD):
        return subprocess.run([self.cli, *args], cwd=self.root, timeout=timeout,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def run(self, *args, expected=0, timeout=HOLD):
        result = self.invoke(*args, timeout=timeout)
        require(result.returncode == expected,
                f"{args}: expected exit {expected}, got {result.returncode}: "
                f"{result.stderr.decode(errors='replace').strip()}")
        return result.stdout

    def instance(self, name):
        return self.root / ".alula" / name

    def journal(self, name):
        return (self.instance(name) / "inst.journal").read_text().splitlines()

    def state(self, name):
        return {f: (self.instance(name) / f).read_bytes() for f in STATE_FILES}

    def arm(self, label):
        """Start one instance: the timer is admitted, its term is on the disk, code 3."""
        before = now_ms()
        out = self.run("start", MACHINE, "--registry", REGISTRY, "--config",
                       "executor.toml", "--input", "input.json", expected=3)
        lines = out.decode().splitlines()
        require(len(lines) == 2 and lines[0].startswith("instance "), f"{label}: wrong start report")
        name = lines[0].split()[1]
        match = re.fullmatch(rf"waiting {REQUEST} until (\d+) - resume {re.escape(name)}", lines[1])
        require(match is not None, f"{label}: wrong waiting report {lines[1]!r}")
        at = int(match[1])
        spent = now_ms() - before
        require(INTERVAL_MS <= at - before <= INTERVAL_MS + 1500,
                f"{label}: term is not now + interval ({at - before} ms)")
        require(self.journal(name) == ["intend timer-1", f"timer timer-1 {at} timer-1"],
                f"{label}: the term is not on the disk before the start returned")
        require(spent < INTERVAL_MS, f"{label}: start waited for the timer")
        return name, at

    def final_output(self, name):
        return f"instance {name}\nfinished Done\nelapsed\n".encode()

    def finished(self, result, name, at, label):
        require(result.returncode == 0,
                f"{label}: expected exit 0, got {result.returncode}: "
                f"{result.stderr.decode(errors='replace').strip()}")
        require(result.stdout == self.final_output(name), f"{label}: wrong report {result.stdout!r}")
        self.verify_final(name, at, label)

    def verify_final(self, name, at, label):
        require(self.journal(name) == [
            "intend timer-1", f"timer timer-1 {at} timer-1",
            f"resolved timer-1 applied elapsed due={at}",
        ], f"{label}: the journal does not show one term and exactly one elapsed\n"
           + "\n".join(self.journal(name)))
        rows = [json.loads(line) for line in
                (self.instance(name) / "inst.events").read_text().splitlines()]
        codes = [row["event"]["code"] for row in rows]
        require(codes.count("machine_finished") == 1, f"{label}: expected exactly one terminal event")
        answers = [row for row in rows
                   if row["event"]["code"] == "event_accepted" and row["request"] == REQUEST]
        require(len(answers) == 1 and answers[0]["event"]["params"]["kind"] == "answered",
                f"{label}: expected exactly one elapsed answer to reach the machine")
        engine = json.loads(json.loads((self.instance(name) / "inst.snapshot").read_bytes())["data"])
        require(engine["state"]["state"] == "Done" and engine["state"]["data"]["fields"]["wakes"] == 1
                and engine["final_text"] == "elapsed" and engine["final_kind"] != "",
                f"{label}: wrong durable final state")
        require(not engine["open_requests"] and engine["closed"] == [REQUEST],
                f"{label}: the timer request is not closed once")

    def quiet_replay(self, name, before, label):
        """A replay after the finish: the journal as it was, at most a `engine_resumed` event, the same machine."""
        after = self.state(name)
        require(after["inst.journal"] == before["inst.journal"], f"{label}: a replay wrote to the journal")
        old = [json.loads(line) for line in before["inst.events"].splitlines()]
        new = [json.loads(line) for line in after["inst.events"].splitlines()]
        require(new[:len(old)] == old, f"{label}: a replay rewrote the event log")
        require(all(row["event"]["code"] == "engine_resumed" for row in new[len(old):]),
                f"{label}: a replay made machine effects: "
                f"{[row['event']['code'] for row in new[len(old):]]}")
        was = json.loads(json.loads(before["inst.snapshot"])["data"])
        now = json.loads(json.loads(after["inst.snapshot"])["data"])
        for key in ("state", "final_kind", "final_text", "open_requests", "closed"):
            require(now[key] == was[key], f"{label}: a replay changed {key}")


def contenders(probe, kinds, label):
    name, at = probe.arm(label)
    commands = [(kind, name) for kind in kinds]
    barrier = threading.Barrier(len(commands), timeout=15)
    results = [None] * len(commands)

    def contend(index):
        barrier.wait()
        results[index] = probe.invoke(*commands[index])  # (command, instance)

    threads = [threading.Thread(target=contend, args=(i,)) for i in range(len(commands))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    final = probe.final_output(name)
    done = 0
    for command, result in zip(commands, results):
        if result.returncode == 0 and result.stdout == final:
            done += 1
        elif result.returncode == 1 and (CONTENTION in result.stderr or
                                       b"instance already owned" in result.stderr):
            pass
        else:
            raise AssertionError(f"{label} {command}: exit {result.returncode}, "
                                 f"{result.stdout!r} {result.stderr!r}")
    require(done >= 1, f"{label}: nobody finished the instance")
    probe.verify_final(name, at, label)
    require(probe.run("resume", name) == final, f"{label}: replay differs")
    print(f"PASS {label}: {done} of {len(commands)} finished, one elapsed", flush=True)


def refused_input(probe, interval):
    """An interval outside the timer's range is refused by the invariant: no request reaches the timer."""
    (probe.root / "input.json").write_text(json.dumps({"interval": interval}))
    result = probe.invoke("start", MACHINE, "--registry", REGISTRY, "--config",
                          "executor.toml", "--input", "input.json")
    require(result.returncode == 1 and b"input rejected: invariant 0" in result.stderr,
            f"interval {interval}: expected the invariant refusal, got "
            f"{result.returncode}: {result.stderr.decode(errors='replace').strip()}")
    name = result.stdout.decode().splitlines()[0].split()[1]
    events = [json.loads(line)["event"] for line in
              (probe.instance(name) / "inst.events").read_text().splitlines()]
    require(events[-1]["code"] == "machine_finished", f"interval {interval}: the instance is not closed")
    require({"code": "input_rejected", "params": {"reason": "invariant", "index": "0"}} in events,
            f"interval {interval}: the journal does not show the invariant refusal\n"
            + "\n".join(str(event) for event in events))
    require(not (probe.instance(name) / "inst.journal").exists(),
            f"interval {interval}: the timer was asked before the refusal")
    (probe.root / "input.json").write_bytes((HERE / "input.json").read_bytes())


with tempfile.TemporaryDirectory() as work:
    probe = Probe(str(Path(sys.argv[1]).resolve()), Path(work))
    for interval in (0, -1, 86400001):
        refused_input(probe, interval)
    print("PASS zero, negative and over-a-day intervals are refused before the timer is asked", flush=True)
    contenders(probe, ["watch", "resume", "watch", "resume"], "race")
    name, at = probe.arm("overdue")
    pending = probe.state(name)
    while now_ms() < at + 100:
        time.sleep(0.01)
    before = time.monotonic()
    probe.finished(probe.invoke("watch", name), name, at, "overdue")
    require((time.monotonic() - before) * 1000 < INTERVAL_MS, "overdue timer waited a full interval")
    frozen = probe.state(name)
    require(probe.run("watch", name) == probe.final_output(name), "changed cached output")
    require(probe.state(name) == frozen, "watch rewrote terminal state")
    # Reconstruct a crash boundary using observed bytes only. The receiver
    # already resolved the timer and the event log got ahead of the snapshot.
    directory = probe.instance(name)
    (directory / "inst.snapshot").write_bytes(pending["inst.snapshot"])
    require(probe.run("watch", name) == probe.final_output(name), "recovery failed")
    recovered = probe.state(name)
    require(recovered["inst.journal"] == frozen["inst.journal"], "second resolution")
    engine = json.loads(json.loads(recovered["inst.snapshot"])["data"])
    require(engine["state"]["data"]["fields"]["wakes"] == 1 and not engine["open_requests"],
            "rollback applied a wake twice")
    suffix = recovered["inst.events"][len(frozen["inst.events"]):]
    require(recovered["inst.events"].startswith(frozen["inst.events"]), "rewritten history")
    restart = json.loads(suffix.splitlines()[0])["event"]
    require(restart["code"] == "engine_resumed" and int(restart["params"]["ignored_lines"]) > 0,
            "missing rollback boundary")
    print("PASS old snapshot with an uncommitted event tail and one recorded resolution")

    require(probe.run("resume", name) == probe.final_output(name), "changed resume output")
    probe.quiet_replay(name, recovered, "resume")
    print("PASS overdue recovery and explicit replay")

    name, at = probe.arm("poll without sleep")
    pending = probe.state(name)
    require(probe.run("poll-timer", name, expected=3) == f"wake {at}\n".encode(), "unexpected wake hint")
    require(probe.state(name) == pending, "early poll changed engine or admission")
    time.sleep(max(0, at - now_ms() + 10) / 1000)
    require(probe.run("poll-timer", name) == b"", "poll exposed machine output")
    probe.verify_final(name, at, "poll")
    done = probe.state(name)
    require(probe.run("poll-timer", name) == b"" and probe.state(name) == done, "poll replay")
    print("PASS poll-timer quiet sleep, due and terminal replay")

    name, at = probe.arm("legacy")
    path = probe.instance(name) / "inst.journal"
    old = f"intend timer-1\nadmit timer-1\ndue timer-1 {at} timer-1\n".encode()
    path.write_bytes(old)
    require(probe.run("watch", name) == probe.final_output(name), "old timer did not resume")
    require(now_ms() >= at, "old timer fired early")
    require(path.read_bytes() == old + f"resolved timer-1 applied elapsed due={at}\n".encode(),
            "old timer was replaced")
    print("PASS complete legacy timer keeps its original deadline")

    name, at = probe.arm("interrupted admission")
    path = probe.instance(name) / "inst.journal"
    initial = json.loads(json.loads(probe.state(name)["inst.snapshot"])["data"])
    opened = initial["open_requests"][0]["waiting"]["sent"]
    # Reconstruct the durable prefix seen on SIGKILL before the timer append.
    path.write_bytes(b"intend timer-1\n")
    time.sleep(0.25)
    require(probe.run("watch", name) == probe.final_output(name), "failed to finish interrupted admission")
    probe.verify_final(name, opened + INTERVAL_MS, "interrupted admission")
    print("PASS interrupted admission uses original request time")

    for bad in ["admit timer-1", "timer timer-1 1 other", "timer timer-1 0 timer-1"]:
        name, at = probe.arm("invalid")
        path = probe.instance(name) / "inst.journal"
        wire = f"intend timer-1\n{bad}\n".encode()
        path.write_bytes(wire)
        require(probe.invoke("poll-timer", name).returncode == 1, "invalid deadline accepted by poll")
        denied = probe.invoke("watch", name)
        require(denied.returncode in (1, 3) and b"finished Done" not in denied.stdout, repr(denied))
        require(path.read_bytes() == wire, "invalid deadline was replaced")
    print("PASS incomplete old admission, foreign generation and invalid deadline")
