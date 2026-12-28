"""Run with python3 -B probes/approval/races.py /path/to/alula."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time


HERE = Path(__file__).resolve().parent
MACHINE = HERE / "release.alula.md"
REGISTRY = HERE / "registry.md"
FIRST = "review-1"
SECOND = "review-2"
CONTENTION = b"instance unavailable or already owned"


def require(condition, message):
    if not condition:
        raise AssertionError(message)


class Probe:
    def __init__(self, cli, root):
        self.cli = cli
        self.root = root
        (root / "executor.toml").write_text('provider_review = "approval"\n')
        (root / "input.json").write_text('{"version":"candidate-7"}')
        (root / "approve").write_bytes(b"approve")
        (root / "reject").write_bytes(b"reject")

    def invoke(self, *args, discard=False):
        return subprocess.run(
            [self.cli, *args], cwd=self.root, timeout=15,
            stdout=subprocess.DEVNULL if discard else subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def run(self, *args, expected=0, discard=False):
        result = self.invoke(*args, discard=discard)
        # Issue stdout is secret. No command output is included in failures.
        require(result.returncode == expected,
                f"{args}: expected exit {expected}, got {result.returncode}")
        return result.stdout

    def instance(self, name):
        return self.root / ".alula" / name

    def record(self, name, request):
        key = hashlib.sha256(f"{len(name)}:{name}{request}".encode()).hexdigest()
        return json.loads((self.instance(name) / f"callback-{key}.json").read_bytes())

    def begin(self, name, machine=MACHINE):
        self.run("prepare", machine, "--id", name, "--registry", REGISTRY,
                 "--config", "executor.toml", "--input", "input.json")
        self.waiting(name, FIRST, b"issuance")

    def waiting(self, name, request, reason):
        result = self.run("resume", name, expected=3)
        require(f"waiting {request} for ".encode() + reason in result,
                f"{name}: expected {request} to wait for {reason.decode()}")

    def issue(self, name, request=FIRST, ttl=60000):
        token = self.run("callback", "issue", name, request, str(ttl)).removesuffix(b"\n")
        require(re.fullmatch(rb"[0-9a-f]{64}", token), f"{name}: invalid token format")
        path = self.root / f"{name}-{request}.token"
        with open(path, "xb", opener=private_file) as secret:
            secret.write(token)
        return path

    def deliver(self, name, token, request=FIRST, body="approve", **options):
        return self.run("callback", "deliver", name, request, token, body, **options)

    def verify_finish(self, name, outcome, payload, resolutions):
        first = self.run("resume", name)
        require(first.splitlines()[-2:] == [f"finished {outcome}".encode(), payload.encode()],
                f"{name}: wrong finish state or payload")
        require(self.run("resume", name) == first, f"{name}: finish changed on restart")

        journal = (self.instance(name) / "inst.journal").read_text().splitlines()
        for request, (resolution, _) in resolutions.items():
            matching = [line for line in journal if line.startswith(f"resolved {request} ")]
            require(matching == [f"resolved {request} {resolution}"],
                    f"{name}/{request}: expected exactly one matching durable resolution")
        require(sum(line.startswith("resolved ") for line in journal) == len(resolutions),
                f"{name}: unexpected extra journal resolution")

        events = [json.loads(line) for line in
                  (self.instance(name) / "inst.events").read_text().splitlines()]
        effects = Counter(
            (row["request"], row["event"]["params"]["kind"])
            for row in events
            if row["event"]["code"] == "event_accepted" and row["request"]
        )
        expected = Counter((request, kind) for request, (_, kind) in resolutions.items())
        require(effects == expected, f"{name}: wrong number or kind of applied decisions")
        require(sum(row["event"]["code"] == "machine_finished" for row in events) == 1,
                f"{name}: expected exactly one terminal event")

        engine = self.engine_snapshot(name)
        require(not engine["open_requests"] and set(engine["closed"]) == set(resolutions),
                f"{name}: durable request closures differ")
        require(engine["state"]["state"] == outcome and engine["final_text"] == payload,
                f"{name}: durable final state or result differs")

    def engine_snapshot(self, name):
        envelope = json.loads((self.instance(name) / "inst.snapshot").read_bytes())
        return json.loads(envelope["data"])

    def accepted(self, name, request=FIRST):
        record = self.record(name, request)
        require(record["stage"] == "accepted" and record["payload"] == "approve",
                f"{name}/{request}: accepted approval was not durable")
        return f"applied approve approval={record['receipt']}", "answered"


def private_file(path, flags):
    return os.open(path, flags, 0o600)


def refused(stage):
    return f"refused NoResult approval={stage}", "refused"


def receipt(value):
    require(re.fullmatch(rb"[0-9a-f]{64}\n", value), "invalid receipt format")
    return value


def race(probe, rounds=12):
    winners = Counter()
    busy = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        for index in range(rounds):
            name = f"race-{index}"
            probe.begin(name)
            token = probe.issue(name)
            barrier = threading.Barrier(2, timeout=15)

            def contender(args):
                barrier.wait()
                return probe.invoke(*args)

            operations = {
                "cancel": ("callback", "cancel", name, FIRST),
                "deliver": ("callback", "deliver", name, FIRST, token, "approve"),
            }
            order = tuple(operations) if index % 2 == 0 else tuple(reversed(operations))
            jobs = {op: pool.submit(contender, operations[op]) for op in order}
            results = {op: job.result() for op, job in jobs.items()}
            require(sorted(r.returncode for r in results.values()) == [0, 1],
                    f"{name}: expected exactly one concurrent operation to succeed")
            winner = next(op for op, result in results.items() if result.returncode == 0)
            loser = results["cancel" if winner == "deliver" else "deliver"]
            expected_error = (b"cannot cancel callback" if winner == "deliver"
                              else b"callback not accepted")
            require(CONTENTION in loser.stderr or expected_error in loser.stderr,
                    f"{name}: unexpected failure from the losing operation")
            winners[winner] += 1
            busy += CONTENTION in loser.stderr

            if winner == "deliver":
                resolution = probe.accepted(name)
                probe.run(*operations["cancel"], expected=1)
                probe.verify_finish(name, "Approved", "approve", {FIRST: resolution})
                require(probe.deliver(name, token) == receipt(results[winner].stdout),
                        f"{name}: winning receipt changed after restart")
            else:
                require(results[winner].stdout == b"cancelled\n",
                        f"{name}: missing cancellation acknowledgement")
                require(probe.record(name, FIRST)["stage"] == "cancelled",
                        f"{name}: cancellation was not durable")
                probe.deliver(name, token, expected=1)
                probe.verify_finish(name, "Rejected", "cancelled", {FIRST: refused("cancelled")})
                probe.deliver(name, token, expected=1)

    print(f"PASS {rounds} concurrent cancel/deliver pairs "
          f"(cancel={winners['cancel']}, deliver={winners['deliver']}, busy={busy})", flush=True)


def wait_until_expired(*records):
    deadline = max(record["expires_at"] for record in records) / 1000
    budget = time.monotonic() + 10
    while time.time() <= deadline:
        require(time.monotonic() < budget, "wall clock did not reach callback expiry")
        time.sleep(min(0.05, max(0.001, deadline - time.time())))


def expiry_and_lost_receipt(probe):
    probe.begin("expired")
    probe.begin("lost-receipt")
    lost = probe.issue("lost-receipt", ttl=5000)
    probe.deliver("lost-receipt", lost, discard=True)
    durable = probe.record("lost-receipt", FIRST)
    expected = hashlib.sha256(
        f"lost-receipt:{FIRST}:{durable['receipt']}".encode()
    ).hexdigest().encode() + b"\n"
    def persisted():
        return [(probe.instance("lost-receipt") / f).read_bytes() for f in ("inst.snapshot", "inst.journal")]
    before = persisted()
    require(receipt(probe.deliver("lost-receipt", lost)) == expected,
            "lost receipt: retry did not return the durable receipt")
    probe.deliver("lost-receipt", lost, body="reject", expected=1)
    require(persisted() == before, "duplicate or conflicting delivery advanced the engine")
    pending = probe.issue("expired", ttl=100)
    wait_until_expired(durable, probe.record("expired", FIRST))

    probe.deliver("expired", pending, expected=1)
    require(probe.record("expired", FIRST)["stage"] == "expired",
            "late delivery did not durably expire the pending approval")
    probe.run("callback", "cancel", "expired", FIRST, expected=1)
    probe.verify_finish("expired", "Rejected", "cancelled", {FIRST: refused("expired")})
    probe.deliver("expired", pending, expected=1)

    probe.deliver("lost-receipt", lost, expected=1)
    require(probe.record("lost-receipt", FIRST) == durable,
            "expiry or conflicting retry changed an accepted decision")
    probe.verify_finish("lost-receipt", "Approved", "approve",
                        {FIRST: probe.accepted("lost-receipt")})
    probe.deliver("lost-receipt", lost, expected=1)
    print("PASS lost receipt, conflicting replay, and pending/accepted expiry", flush=True)


def files_under(path):
    return {f.relative_to(path): f.read_bytes() for f in path.rglob("*") if f.is_file()}


def inspect_approval(probe, name, machine):
    snapshot = probe.root / "engine.json"
    engine = probe.engine_snapshot(name)
    snapshot.write_bytes((probe.instance(name) / "inst.snapshot").read_bytes())
    event = probe.root / "answer.json"
    event.write_text(json.dumps({
        "kind": "answered", "name": "answer", "request": SECOND, "input": "approve",
    }))
    before = files_under(probe.root)
    args = ("inspect", machine, snapshot, event, "--registry", REGISTRY, "--json")
    report = json.loads(probe.run(*args))
    require(json.loads(probe.run(*args)) == report, "inspect: result changed on replay")
    require(files_under(probe.root) == before, "inspect: created or changed files")
    require(report["before"] == engine["state"] and report["transition"] == "go",
            "inspect: wrong before state or transition")
    require(report["matched_rows"] == ["Review#1", "Decide#1", "end:Approved#1"],
            "inspect: wrong selected approval rows")
    require(report["planned_orders"] == [
        {"kind": "finish", "failure": None, "text": "approve"}, {"kind": "save"},
    ], "inspect: wrong approval plan")
    return report["after"]


def second_opening(probe):
    name = "reopened"
    machine = probe.root / "retry.alula.md"
    source = MACHINE.read_text()
    original = '| failure(reason) | | output = "cancelled" | Rejected |'
    require(source.count(original) == 1, "approval fixture failure row changed")
    machine.write_text(source.replace(original, original.replace("Rejected", "Review")))
    probe.begin(name, machine)
    old = probe.issue(name)
    probe.run("callback", "cancel", name, FIRST)
    probe.waiting(name, SECOND, b"issuance")
    current = probe.issue(name, SECOND)
    probe.deliver(name, old, expected=1)
    probe.deliver(name, old, SECOND, expected=1)
    require(probe.record(name, FIRST)["stage"] == "cancelled"
            and probe.record(name, SECOND)["stage"] == "open",
            "old token changed either opening")
    probe.waiting(name, SECOND, b"approval")
    predicted = inspect_approval(probe, name, machine)
    original_receipt = receipt(probe.deliver(name, current, SECOND))
    probe.deliver(name, current, SECOND, body="reject", expected=1)
    probe.verify_finish(name, "Approved", "approve",
                        {FIRST: refused("cancelled"), SECOND: probe.accepted(name, SECOND)})
    require(probe.engine_snapshot(name)["state"] == predicted,
            "inspect: predicted state differs from the real approval resume")
    require(probe.deliver(name, current, SECOND) == original_receipt,
            "second opening: receipt changed after finish")
    probe.deliver(name, old, SECOND, expected=1)
    print("PASS old token isolation on second opening and read-only inspect parity", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    args = parser.parse_args()
    cli = args.cli.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="alula-approval-") as work:
        probe = Probe(cli, Path(work))
        race(probe)
        expiry_and_lost_receipt(probe)
        second_opening(probe)


if __name__ == "__main__":
    main()
