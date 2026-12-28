"""Black-box acceptance of `verify --progress` on real machines (Python stdlib only).

Run from the repository root against a native CLI:
    python3 -I probes/native_analysis/progress.py --native /path/to/alula
    python3 -I probes/native_analysis/progress.py --native /path/to/alula --reference /path/to/old/alula

The suite shares the fixtures and the driver of `proof.py` and knows the command only through its
flags, exit codes and reports. `--progress` checks that every run of the scenario events reaches an
accepting state, counting the events that leave the snapshot unchanged. A violated check exits 1
with a counterexample of kind `cycle` (a `path` of edges to a snapshot and a `cycle` of edges that
return to the same snapshot) or `unreachable` (a finish outside the goal). A budget that ends the
search without a counterexample exits 2. Without `--progress` the command must report what it
reported before; with `--reference` the default reports of both executables are compared. Exit 0
when every check passes, 1 otherwise, 2 when the setup cannot run.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import proof  # noqa: E402  the shared fixtures and driver

# Every machine starts already started, so that `start` is not an event that stays in Idle.
STARTED = {"state": "Idle", "started": True, "input": None, "data": None}
EDGE = {"event_index", "label", "transition", "matched_rows", "orders", "report_sha256"}
TRAP_EXIT = '| signal(next) |  | stop_reason = "closed" | Closed |'

# A chain Idle -> Ping -> Pong with every other event leaving for Trap, which ends in Closed. Only
# `knock` in Pong can keep the run going; what it does is replaced per machine: a self-loop, a
# two-edge ring with Ping, or the exit.
RING = r"""# Machine: Ring

- machine: Ring
- revision: 1
- alula_version: 0.37
- language: en

## Data

| name | type | initial | non_decreasing |
|---|---|---|---|
| stop_reason | "" \| "closed" | "" | — |

## Parties

| name | id | kind | setting | parse | profile | signals | counter |
|---|---|---|---|---|---|---|
| user | user | free_input | — | — | — | next, back, knock | — |

## States

- Initial state: Idle

### Idle — appeal
- Party: user

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(next) |  | | Ping |
| signal(knock) |  | | Trap |
| signal(back) |  | | Trap |

### Ping — appeal
- Party: user

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(back) |  | | Trap |
| signal(next) |  | | Trap |
| signal(knock) |  | | Pong |

### Pong — appeal
- Party: user

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(knock) |  | | PONG_KNOCK |
| signal(back) |  | | Trap |
| signal(next) |  | | Trap |

### Trap — appeal
- Party: user

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(next) |  | stop_reason = "closed" | Closed |
| signal(back) |  | stop_reason = "closed" | Closed |
| signal(knock) |  | stop_reason = "closed" | Closed |

### Closed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Closed | true | Response("done") |
"""

# The one event of these machines that proof.py does not name. It gets its own step, like the others.
proof.SCENARIOS.setdefault("knock", {"label": "knock", "event": {"kind": "input", "name": "knock", "step": 7, "at": 7000}})

CHECKS = []
_native = _reference = None


def check(function):
    CHECKS.append(function)
    return function


def sha(path):
    return proof.sha(path)


def labels(edges):
    return [edge["label"] for edge in edges]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def machine(name, pong_knock, unlisted=False):
    """A copy of the machine in the private directory, checked by the CLI itself.

    With `unlisted` the party also has the signal `done`, which stands in Trap alone: everywhere
    else the event has no row and leaves the snapshot unchanged.
    """
    if name in proof._versions:
        return proof._versions[name]
    text = RING.replace("Ring", name).replace("PONG_KNOCK", pong_knock)
    if unlisted:
        assert text.count("next, back, knock |") == 1 and text.count(TRAP_EXIT) == 1
        text = text.replace("next, back, knock |", "next, back, knock, done |")
        text = text.replace(TRAP_EXIT, '| signal(done) |  | stop_reason = "closed" | Closed |\n' + TRAP_EXIT)
    folder = proof._work / "machines" / name
    folder.mkdir(parents=True)
    (folder / f"{name}.alula.md").write_text(text, encoding="utf-8")
    for side in (proof.REGISTRY, proof.JOURNAL):
        (folder / side.name).write_bytes(side.read_bytes())
    path = folder / f"{name}.alula.md"
    checked = proof.run([_native], "check", path)
    assert checked.returncode == 0, f"{name} does not pass alula check: {checked.stdout}{checked.stderr}"
    proof._versions[name] = path
    return path


def document(names, accept, start=STARTED):
    return {"start": start, "accept": accept, "events": [proof.SCENARIOS[name] for name in names]}


def write(body):
    path = proof._work / "scenario.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def progress(source, path, *flags):
    return proof.verify(source, path, "--progress", *flags)


def inspect(source, snapshot, event):
    """One plain `alula inspect` step, independent of the verify command under test."""
    folder = proof._work / "replay"
    folder.mkdir(exist_ok=True)
    (folder / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
    (folder / "event.json").write_text(json.dumps(event), encoding="utf-8")
    proc = proof.run([_native], "inspect", source, folder / "snapshot.json", folder / "event.json", "--json")
    assert proc.returncode == 0, proc.stderr[:300]
    return json.loads(proc.stdout)


def replay(source, body, edges):
    """Step the edges with `alula inspect` from the scenario start.

    Every edge must be a normal trace entry that carries the digest of the inspect report of its own
    step. Returns the reports of all steps.
    """
    snapshot, reports = body["start"], []
    for edge in edges:
        assert set(edge) == EDGE, sorted(edge)
        assert edge["label"] == body["events"][edge["event_index"]]["label"]
        report = inspect(source, snapshot, body["events"][edge["event_index"]]["event"])
        assert digest(report) == edge["report_sha256"], "the edge does not carry the digest of its inspect step"
        assert (report["transition"], report["matched_rows"]) == (edge["transition"], edge["matched_rows"])
        assert [order["kind"] for order in report["planned_orders"]] == [order["kind"] for order in edge["orders"]]
        snapshot = report["after"]
        reports.append(report)
    return reports


def snapshot_after(reports):
    return reports[-1]["after"] if reports else None


def sound_cycle(source, body, example):
    """The path and the cycle replay with inspect; the cycle returns to the entry snapshot."""
    assert example["kind"] == "cycle", example
    path, cycle = example["path"], example["cycle"]
    assert isinstance(path, list) and isinstance(cycle, list) and cycle, example
    reports = replay(source, body, path + cycle)
    for report in reports:
        assert report["after"]["state"] not in body["accept"], "the path passes through an accepting state"
        assert not any(order["kind"] == "finish" for order in report["planned_orders"]), "the path finishes"
    entry = snapshot_after(replay(source, body, path)) or body["start"]
    assert reports[-1]["after"] == entry, "the cycle does not return to the entry snapshot"
    assert replay(source, body, path + cycle + cycle)[-1]["after"] == entry, "the cycle does not repeat"
    return entry


def pins_of(report, source, path):
    assert report["sha256"]["machine"] == sha(source), "the machine pin is wrong"
    assert report["sha256"]["scenario"] == sha(path), "the scenario pin is wrong"
    assert report["sha256"]["cli"] == sha(_native), "the CLI pin is wrong"
    assert report["sha256"]["registry.md"] == sha(proof.REGISTRY)
    assert report["sha256"]["journal.md"] == sha(proof.JOURNAL)


# --- progress -------------------------------------------------------------------------------


@check
def progress_self_loop_is_a_cycle():
    source = machine("Loop", "Pong")
    path = write(document(["next", "back", "knock"], ["Closed"]))
    report = proof.report_of(progress(source, path), 1)
    example = report["counterexample"]
    assert report["verdict"] == "violated" and report["cutoff"] == [] and report["machine"] == "Loop"
    assert report["budgets"] == {"steps": 5000, "states": 5000, "depth": 12}
    assert report["progress"] == "all_event_sequences"
    # Idle -> Ping -> Pong and `knock` keeps Pong: the only endless run. The entry is the snapshot
    # the cycle returns to, the second visit of Pong, which carries the rows taken by `knock`.
    assert labels(example["path"]) == ["next", "knock", "knock"] and labels(example["cycle"]) == ["knock"], example
    assert sound_cycle(source, document(["next", "back", "knock"], ["Closed"]), example)["state"] == "Pong"
    pins_of(report, source, path)
    # The same example on every run of one invocation and in a fresh one.
    repeated = proof.report_of(progress(source, path, "--repeat", "3"), 1)
    assert repeated["counterexample"] == example
    assert repeated["evidence"]["repeat"] == 3 and repeated["evidence"]["identical"] is True
    assert len(repeated["evidence"]["runs"]) == 3 and len({json.dumps(run, sort_keys=True) for run in repeated["evidence"]["runs"]}) == 1
    assert repeated["evidence"]["runs"][0]["order_sha256"] == report["order_sha256"]
    assert len(repeated["evidence"]["runs"][0]["witness_sha256"]) == 64
    assert proof.report_of(progress(source, path), 1)["counterexample"] == example
    text = progress(source, path)
    assert text.returncode == 1 and "cycle" in text.stdout and "knock" in text.stdout, text.stdout[:400]


@check
def progress_two_edge_ring_is_a_cycle():
    source = machine("Ring", "Ping")
    body = document(["next", "back", "knock"], ["Closed"])
    report = proof.report_of(progress(source, write(body)), 1)
    example = report["counterexample"]
    sound_cycle(source, body, example)
    # The only endless run is Ping <-> Pong; the entry is the first or the second visit of Ping.
    assert labels(example["cycle"]) == ["knock", "knock"], example
    assert labels(example["path"] + example["cycle"]) in (
        ["next", "knock", "knock", "knock"], ["next", "knock", "knock", "knock", "knock"]), example
    assert labels(example["path"])[0] == "next" and "back" not in labels(example["path"] + example["cycle"])
    # The order of the events in the file changes nothing.
    swapped = document(["knock", "back", "next"], ["Closed"])
    other = proof.report_of(progress(source, write(swapped)), 1)["counterexample"]
    sound_cycle(source, swapped, other)
    assert labels(other["path"] + other["cycle"]) == labels(example["path"] + example["cycle"]), other


@check
def progress_counts_the_events_without_a_row():
    # `done` has a row in Trap alone. In Idle it stays, so the initial snapshot has an endless run:
    # an empty path and a cycle of one stay.
    source = machine("Unlisted", "Trap", unlisted=True)
    body = document(["next", "back", "knock", "done"], ["Closed"])
    report = proof.report_of(progress(source, write(body)), 1)
    example = report["counterexample"]
    assert example["kind"] == "cycle" and example["path"] == [] and labels(example["cycle"]) == ["done"], example
    assert example["cycle"][0]["transition"] == "stay"
    assert sound_cycle(source, body, example) == STARTED
    # A cycle at the initial snapshot is found whatever the budget: a violation is not a cut-off.
    cut = proof.report_of(progress(source, write(body), "--budget-depth", "1"), 1)
    assert cut["verdict"] == "violated" and cut["counterexample"]["kind"] == "cycle", cut["cutoff"]
    # Without --progress a path to Closed exists from every state and the machine is verified.
    plain = proof.report_of(proof.verify(source, write(body)), 0)
    assert plain["verdict"] == "verified" and plain["counterexample"] is None and plain["cutoff"] == []


@check
def progress_passes_when_every_run_finishes():
    source = machine("Pass", "Trap")
    body = document(["next", "back", "knock"], ["Closed"])
    path = write(body)
    first = proof.report_of(progress(source, path), 0)
    assert first["verdict"] == "verified" and first["counterexample"] is None and first["cutoff"] == []
    assert first["summary"]["finished"] >= 1 and first["summary"]["accept"] >= 1 and first["summary"]["leaves"] == 0
    assert first["used"]["states"] >= 3 and first["steps"] == first["used"]["steps"] >= 3
    pins_of(first, source, path)
    # Passing is not a matter of luck: every run of a repeated search agrees with the first one.
    repeated = proof.report_of(progress(source, path, "--repeat", "4"), 0)
    assert repeated["verdict"] == "verified" and repeated["counterexample"] is None
    assert first["progress"] == "all_event_sequences"
    assert repeated["evidence"]["repeat"] == 4 and repeated["evidence"]["identical"] is True
    assert len(repeated["evidence"]["runs"]) == 4 and len({json.dumps(run, sort_keys=True) for run in repeated["evidence"]["runs"]}) == 1
    assert repeated["evidence"]["runs"][0]["order_sha256"] == first["order_sha256"]
    assert proof.report_of(progress(source, path), 0)["order_sha256"] == first["order_sha256"]
    # The other flags of verify keep their meaning.
    assert proof.report_of(progress(source, path, "--budget-depth", "0"), 0)["budgets"]["depth"] == 0
    shown = proof.report_of(progress(source, path, "--show-states"), 0)
    assert shown["verdict"] == "verified" and shown["counterexample"] is None
    assert progress(source, path).returncode == 0


@check
def progress_finish_outside_the_goal_is_unreachable():
    source = machine("Pass", "Trap")
    body = document(["next", "back", "knock"], ["Pong"])
    path = write(body)
    report = proof.report_of(progress(source, path), 1)
    example = report["counterexample"]
    assert report["verdict"] == "violated" and report["cutoff"] == []
    assert example["kind"] == "unreachable" and labels(example["path"]) == ["back", "next"], example
    reports = replay(source, body, example["path"])
    for step in reports[:-1]:
        assert step["after"]["state"] not in body["accept"] and "finish" not in [o["kind"] for o in step["planned_orders"]]
    assert "finish" in [order["kind"] for order in example["path"][-1]["orders"]]
    assert reports[-1]["after"]["state"] == "Closed" and "Closed" not in body["accept"]
    pins_of(report, source, path)
    assert proof.report_of(progress(source, path, "--repeat", "2"), 1)["counterexample"] == example
    # The default reachability check refuses the same scenario for the lack of a path from Trap.
    plain = proof.report_of(proof.verify(source, path), 1)
    assert plain["verdict"] == "violated" and plain["counterexample"]["kind"] == "unreachable"
    assert "progress" not in plain


@check
def progress_cycle_on_retry_keeps_payloads_private():
    # The real machine: in Ask before and after the request most events stay, so the run never ends.
    start = {"state": "Ask", "started": False, "input": None, "data": None}
    body = document(["start", "answer", "accept", "again"], ["Accepted"], start=start)
    path = write(body)
    report = proof.report_of(progress(proof.SOURCE, path), 1)
    example = report["counterexample"]
    assert report["verdict"] == "violated" and example["kind"] == "cycle", example
    # Before the request is sent the answer only stays in Ask: the cycle is the answer itself.
    assert example["path"] == [] and labels(example["cycle"]) == ["answer"], example
    sound_cycle(proof.SOURCE, body, example)
    assert body["events"][example["cycle"][0]["event_index"]]["event"]["input"] == proof.SECRET
    pins_of(report, proof.SOURCE, path)
    text = json.dumps(report)
    assert proof.SECRET not in text and proof.QUESTION not in text, "a payload is in the default report"
    assert all(len(edge["report_sha256"]) == 64 for edge in example["cycle"])
    plain = progress(proof.SOURCE, path)
    assert plain.returncode == 1 and proof.SECRET not in plain.stdout + plain.stderr
    assert proof.QUESTION not in plain.stdout + plain.stderr


@check
def progress_budget_cut_is_inconclusive():
    source = machine("Loop", "Pong")
    body = document(["next", "back", "knock"], ["Closed"])
    for flag, reason in (("--budget-depth", "depth"), ("--budget-states", "states"), ("--budget-steps", "steps")):
        report = proof.report_of(progress(source, write(body), flag, "1"), 2)
        assert report["verdict"] == "inconclusive" and report["cutoff"] == [reason], (flag, report["cutoff"])
        assert report["counterexample"] is None and report["budgets"][reason] == 1
        assert report["evidence"]["identical"] is True and report["machine"] == "Loop"
        assert progress(source, write(body), flag, "1").returncode == 2
    # The cycle closes three events from the start and shows on the fourth: with room for them the
    # violation is definite.
    assert proof.report_of(progress(source, write(body), "--budget-depth", "4"), 1)["counterexample"]["kind"] == "cycle"
    passing = machine("Pass", "Trap")
    cut = proof.report_of(progress(passing, write(document(["next", "back", "knock"], ["Closed"])),
                               "--budget-depth", "1"), 2)
    assert cut["verdict"] == "inconclusive" and cut["cutoff"] == ["depth"] and cut["counterexample"] is None


@check
def progress_requires_accept():
    source = machine("Loop", "Pong")
    events = document(["next", "back", "knock"], ["Closed"])["events"]
    for broken in ({"start": STARTED, "events": events},
                   {"start": STARTED, "events": events, "accept": []},
                   {"start": STARTED, "events": events, "accept": "Closed"},
                   {"start": STARTED, "events": events, "forbid": [{"where": "state", "value": {"state": "Pong"}}]}):
        proc = progress(source, write(broken))
        assert proc.returncode == 3 and not proc.stdout.strip() and proc.stderr.strip(), (broken, proc.stderr[:200])
    good = write(document(["next", "back", "knock"], ["Closed"]))
    for flags in (("--repeat", "0"), ("--budget-steps", "0"), ("--budget-depth", "x"), ("--timeout", "1")):
        proc = progress(source, good, *flags)
        assert proc.returncode == 3 and not proc.stdout.strip(), (flags, proc.stderr[:200])
    proc = proof.verify(proof._work / "absent.alula.md", good, "--progress")
    assert proc.returncode == 3 and not proc.stdout.strip()
    (bad := proof._work / "broken.json").write_text("{", encoding="utf-8")
    proc = proof.verify(source, bad, "--progress")
    assert proc.returncode == 3 and not proc.stdout.strip()


@check
def default_mode_is_unchanged():
    loop, ring, passing = machine("Loop", "Pong"), machine("Ring", "Ping"), machine("Pass", "Trap")
    cases = [(loop, document(["next", "back", "knock"], ["Closed"]), 0),
             (ring, document(["next", "back", "knock"], ["Closed"]), 0),
             (ring, document(["next", "back", "knock"], ["Closed"]), 0, "--repeat", "2"),
             (passing, document(["next", "back", "knock"], ["Pong"]), 1)]
    for source, body, code, *flags in cases:
        path = write(body)
        proc = proof.verify(source, path, *flags)
        report = proof.report_of(proc, code)
        assert report["verdict"] == ("verified" if code == 0 else "violated") and report["cutoff"] == []
        assert (report["counterexample"] is None) == (code == 0)
        assert set(report) == {"machine", "verdict", "budgets", "used", "summary", "cutoff", "counterexample", "steps",
                               "order_sha256", "reports_sha256", "sha256", "evidence"}
        if _reference:
            other = proof.run(_reference, "verify", source, "--scenario", path, "--json", *flags)
            assert other.returncode == code and other.stderr == "", (other.returncode, other.stderr[:200])
            # The pin of the running executable is the one field that differs between two binaries.
            assert {k: v for k, v in json.loads(other.stdout).items() if k != "sha256"} == \
                {k: v for k, v in report.items() if k != "sha256"}, "the default report differs from the reference CLI"
            assert {k: v for k, v in json.loads(other.stdout)["sha256"].items() if k != "cli"} == \
                {k: v for k, v in report["sha256"].items() if k != "cli"}
    if _reference:
        # The older CLI does not know the flag and must refuse it instead of ignoring it.
        proc = proof.run(_reference, "verify", loop, "--scenario", write(cases[0][1]), "--progress", "--json")
        assert proc.returncode != 0 and not proc.stdout.strip(), proc.stdout[:200]


def main(argv=None):
    global _native, _reference
    parser = argparse.ArgumentParser(prog="progress", description=__doc__.splitlines()[0])
    parser.add_argument("--native", required=True, help="a CLI with `verify --progress`; it also inspects")
    parser.add_argument("--reference", help="an older CLI without --progress, for the default-mode comparison")
    parser.add_argument("--only", action="append", help="run the checks whose name contains this text")
    args = parser.parse_args(argv)
    _native = str(Path(args.native).resolve())
    if not (Path(_native).is_file() and os.access(_native, os.X_OK)):
        print(f"progress: {_native} is not an executable file", file=sys.stderr)
        return 2
    if args.reference:
        _reference = shlex.split(args.reference)
        _reference[0] = str(Path(_reference[0]).resolve())
        if not (Path(_reference[0]).is_file() and os.access(_reference[0], os.X_OK)):
            print(f"progress: {_reference[0]} is not an executable file", file=sys.stderr)
            return 2
    for source in (proof.SOURCE, proof.REGISTRY, proof.JOURNAL):
        if not source.is_file():
            print(f"progress: {source} is missing", file=sys.stderr)
            return 2
    proof._verify, proof._inspect, proof._driver = [_native, "verify"], _native, []
    failures = selected = 0
    started = time.monotonic()
    for function in CHECKS:
        if args.only and not any(part in function.__name__ for part in args.only):
            continue
        selected += 1
        clock = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="alula-progress-") as tmp:
                proof._work, proof._versions = Path(tmp), {}
                function()
        except (AssertionError, subprocess.SubprocessError, OSError, KeyError, TypeError, ValueError,
                json.JSONDecodeError) as problem:
            failures += 1
            print(f"FAIL {function.__name__} ({time.monotonic() - clock:.1f}s): {problem}")
        else:
            print(f"pass {function.__name__} ({time.monotonic() - clock:.1f}s)")
    print(f"{selected - failures} of {selected} checks passed in {time.monotonic() - started:.1f}s")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
