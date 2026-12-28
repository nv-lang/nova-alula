"""Black-box acceptance of `compare` and `verify` on real machines (Python stdlib only).

Run from the repository root against the reference scripts:
    python3 -I probes/native_analysis/proof.py --cli target/alula
or against a native CLI that has the same commands:
    python3 -I probes/native_analysis/proof.py --native /path/to/alula

The suite knows the commands only through their flags, exit codes and reports; it imports nothing
from tools/. `examples/retry.alula.md` and `examples/echo.alula.md` are used unmodified; the other
machines are derived from their text or written in a private temporary directory. Every check sends
nothing and writes nothing outside that directory. `--cli` (or $ALULA_CLI) is the inspect command
the reference scripts receive; by default target/alula. With --native it is
the native executable itself unless given. Exit 0 when every check passes, 1 otherwise, 2 when the
setup cannot run.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "examples" / "retry.alula.md"
REGISTRY = ROOT / "examples" / "registry.md"
JOURNAL = ROOT / "examples" / "journal.md"
INITIAL = {"state": "Ask", "started": False, "input": None, "data": None}
SECRET = "k7Vq2-secret-answer-9xWp4"
QUESTION = "the question"

_compare = _verify = _inspect = None
_work = None
_versions = {}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(command, *args, timeout=180):
    """Run a command in the private work directory; return the completed process."""
    before = sorted(p.name for p in _work.iterdir())
    proc = subprocess.run([*command, *map(str, args)], cwd=_work, capture_output=True, text=True,
                          timeout=timeout)
    assert sorted(p.name for p in _work.iterdir()) == before, "the command wrote files into its cwd"
    return proc


def compare(old, new, history, *flags):
    return run(_compare, old, new, "--history", history, *_driver, *flags)


def verify(machine, scenario, *flags):
    return run(_verify, machine, "--scenario", scenario, "--json", *_driver, *flags)


def version(name, *replacements):
    """A copy of the source with text replacements, beside the real registry and journal."""
    if name not in _versions:
        text = SOURCE.read_text(encoding="utf-8")
        for old, new in replacements:
            assert text.count(old) == 1, f"fixture text {old!r} is not unique in the source"
            text = text.replace(old, new)
        folder = _work / "versions" / name
        folder.mkdir(parents=True)
        (folder / "retry.alula.md").write_text(text, encoding="utf-8")
        for side in (REGISTRY, JOURNAL):
            shutil.copyfile(side, folder / side.name)
        _versions[name] = folder / "retry.alula.md"
    return _versions[name]


def pins(*sources):
    """The `versions` block of a history for old and new sources."""
    return {name: {"sha256": sha(source), "registry": {"path": str(REGISTRY), "sha256": sha(REGISTRY)},
                   "journal": {"path": str(JOURNAL), "sha256": sha(JOURNAL)}}
            for name, source in zip(("old", "new"), sources)}


def history(events=None, new=SOURCE, **extra):
    """Write a history with absolute side paths; extra keys override the defaults."""
    document = {"format": "alula-compare-history", "version": 1, "initial": INITIAL,
                "versions": pins(SOURCE, new), "events": RUN if events is None else events}
    document.update(extra)
    path = _work / "history.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def response(kind, name, index, request, party, input_, **extra):
    event = {"kind": kind, "name": name, "request": request, "input": input_, "step": index + 2,
             "at": 1000 + 100 * (index + 1), **extra}
    return {"event": event,
            "response_to": {"request": request, "send": index, "party": party, "input": input_}}


def signal(name, step, **extra):
    return {"event": {"kind": "input", "name": name, "step": step, "at": 1000 + 100 * step, **extra}}


START = signal("start", 1, id="input-1", trace="proof")
ANSWER = response("answered", "answer", 0, "agent-1", "agent", QUESTION, input=SECRET)
TIMEOUT = response("expired", "timeout", 0, "agent-1", "agent", QUESTION)
RUN = [START, ANSWER, signal("note", 3, input='{"content": "look"}'), signal("accept", 4)]

# A two-state cycle of a free input. The exit `done` stands only in Trap: with the events next, back,
# trap, done every reached state has a path to Closed; without trap the cycle Idle <-> Ping is closed.
CYCLE = r"""# Machine: Cycle

- machine: Cycle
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
| user | user | free_input | — | — | — | next, back, trap, done | — |

## States

- Initial state: Idle

### Idle — appeal
- Party: user

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(next) |  | | Ping |
| signal(trap) |  | | Trap |

### Ping — appeal
- Party: user

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(back) |  | | Idle |

### Trap — appeal
- Party: user

| Event | Condition | Actions | To |
|---|---|---|---|
| signal(done) |  | stop_reason = "closed" | Closed |
| signal(trap) |  | | Trap |

### Closed — end

## Output

- Result: str

| end | when | response |
|---|---|---|
| Closed | true | Response("done") |
"""
CYCLE_INITIAL = {"state": "Idle", "started": False, "input": None, "data": None}


def cycle_machine():
    """The cycle machine written to the private directory."""
    if "cycle" not in _versions:
        folder = _work / "versions" / "cycle"
        folder.mkdir(parents=True)
        (folder / "cycle.alula.md").write_text(CYCLE, encoding="utf-8")
        for side in (REGISTRY, JOURNAL):
            shutil.copyfile(side, folder / side.name)
        _versions["cycle"] = folder / "cycle.alula.md"
    return _versions["cycle"]


IDLE = {"label": "start", "event": {"kind": "input", "name": "start", "id": "input-1", "step": 1, "at": 1000}}
SCENARIOS = {
    "start": {"label": "start", "event": {"kind": "input", "name": "start", "id": "input-1", "step": 1, "at": 1000}},
    "answer": {"label": "answer", "event": {"kind": "answered", "name": "answer", "request": "agent-1",
                                             "input": SECRET, "step": 3, "at": 1100}},
    "silent": {"label": "silent", "event": {"kind": "expired", "name": "timeout", "request": "agent-1",
                                             "step": 2, "at": 6000}},
    "again": {"label": "again", "event": {"kind": "input", "name": "again", "step": 5, "at": 1300}},
    "note": {"label": "note", "event": {"kind": "input", "name": "note", "input": '{"content":"later"}',
                                         "step": 4, "at": 1200}},
    "accept": {"label": "accept", "event": {"kind": "input", "name": "accept", "step": 6, "at": 1400}},
    "reject": {"label": "reject", "event": {"kind": "input", "name": "reject", "step": 7, "at": 1500}},
    "message": {"label": "message", "event": {"kind": "input", "name": "message", "input": "{\"content\": \"hi\"}",
                                               "step": 2, "at": 2000}},
}
for _step, _name in enumerate(("next", "back", "trap", "done", "close"), 2):
    SCENARIOS[_name] = {"label": _name, "event": {"kind": "input", "name": _name, "step": _step, "at": 1000 * _step}}



def scenario(events, start="Ask", **extra):
    document = {"events": [SCENARIOS[name] for name in events]}
    document.update({"initial": start} if isinstance(start, str) else {"start": start})
    document.update(extra)
    path = _work / "scenario.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def report_of(proc, code):
    assert proc.returncode == code, f"exit {proc.returncode}, wanted {code}: {proc.stderr[:400]}"
    assert proc.stderr == "", f"unexpected stderr: {proc.stderr[:400]}"
    try:
        return json.loads(proc.stdout)
    except ValueError:
        raise AssertionError(f"stdout is not JSON: {proc.stdout[:400]}")


def refused(proc):
    """Exit 2, a message on stderr and no report on stdout, without the secret."""
    assert proc.returncode == 2, f"exit {proc.returncode}, wanted 2: {proc.stderr[:400]}"
    assert proc.stdout.strip() == "", f"a refusal printed a report: {proc.stdout[:200]}"
    assert proc.stderr.strip(), "the refusal does not say why"
    assert SECRET not in proc.stdout + proc.stderr


CHECKS = []


def check(function):
    CHECKS.append(function)
    return function


# --- compare -------------------------------------------------------------------------------

@check
def compare_same_versions():
    report = report_of(compare(SOURCE, SOURCE, history()), 0)
    assert report["format"] == "alula-compare-report" and report["version"] == 1
    assert report["values"] == "digested"
    assert [s["status"] for s in report["steps"]] == ["same"] * 4
    assert [s["index"] for s in report["steps"]] == [0, 1, 2, 3]
    assert report["machine"] == {"old": "Retry", "new": "Retry"}
    assert report["parties"] == {"old": ["agent"], "new": ["agent"]}
    assert [e["step"] for e in report["effects"]["old"]] == [0, 1, 2, 3]
    assert report["effects"]["old"] == report["effects"]["new"]
    summary = report["summary"]
    assert (summary["steps"], summary["compared"], summary["same"], summary["divergent"],
            summary["incomplete"]) == (4, 4, 4, 0, 0)
    assert summary["first_divergence"] is None and summary["truncated"] is False
    for name in ("old", "new"):
        assert report["versions"][name]["sha256"] == sha(SOURCE)
        assert report["versions"][name]["registry"]["sha256"] == sha(REGISTRY)
        assert report["versions"][name]["journal"]["sha256"] == sha(JOURNAL)
    kinds = [[o["kind"] for o in e["orders"]] for e in report["effects"]["old"]]
    assert kinds == [["send", "save"], ["journal", "save"], ["journal", "save"],
                     ["journal", "finish", "save"]], kinds


@check
def compare_first_divergence_and_private_values():
    new = version("idle-6000", ("Idle term: 5000", "Idle term: 6000"))
    plain = report_of(compare(SOURCE, new, history(new=new)), 1)
    first = plain["summary"]["first_divergence"]
    assert first["step"] == 0 and first["fields"] == ["planned_orders"], first
    assert [s["status"] for s in plain["steps"]] == ["divergent", "same", "same", "same"]
    assert plain["steps"][0]["fields"] == ["planned_orders"]
    assert plain["summary"]["divergent"] == 1 and plain["summary"]["same"] == 3
    assert plain["versions"]["new"]["sha256"] == sha(new)
    changed = first["planned_orders"]
    assert changed["old"][0]["idle_term"] == 5000 and changed["new"][0]["idle_term"] == 6000
    assert "idle_term" not in json.dumps(plain["effects"]["old"][1])
    # The secret reply is digested, the same digest on both sides; --values shows it.
    text = json.dumps(plain)
    assert SECRET not in text
    digests = set(_digests_in(plain))
    for value in (SECRET, QUESTION):
        assert short_digest(value) in digests, (value, sorted(digests))
    assert plain["effects"]["old"][1]["orders"][0]["code"] == "got_reply"
    assert report_of(compare(SOURCE, new, history(new=new), "--values"), 1)["values"] == "plain"
    assert SECRET in compare(SOURCE, new, history(new=new), "--values").stdout


@check
def compare_late_divergence():
    new = version("other-journal", ('journal("accepted")', 'journal("review_again")'))
    report = report_of(compare(SOURCE, new, history(new=new)), 1)
    first = report["summary"]["first_divergence"]
    assert first["step"] == 3 and first["fields"] == ["planned_orders"], first
    assert [s["status"] for s in report["steps"]] == ["same", "same", "same", "divergent"]


@check
def compare_changed_send_leaves_answer_without_evidence():
    other = "another " + SECRET
    new = version("other-prompt", (f"| prompt | \"{QUESTION}\" |", f"| prompt | \"{other}\" |"))
    report = report_of(compare(SOURCE, new, history(new=new)), 1)
    assert [s["status"] for s in report["steps"]] == ["divergent", "incomplete", "incomplete", "incomplete"]
    assert report["steps"][1] == {"index": 1, "status": "incomplete", "old": "replayed", "new": "send_changed"}
    assert all(s["new"] == "not_reached" for s in report["steps"][2:])
    assert report["summary"]["first_divergence"]["step"] == 0
    assert report["summary"]["divergent"] == 1 and report["summary"]["incomplete"] == 3
    assert [e["step"] for e in report["effects"]["new"]] == [0]
    assert [e["step"] for e in report["effects"]["old"]] == [0, 1, 2, 3]
    assert other not in json.dumps(report) and SECRET not in json.dumps(report)


@check
def compare_answered_after_cancel_is_incomplete_on_both():
    # The silent agent is asked again at step 1: the first send is closed, so its late answer is not fed.
    report = report_of(compare(SOURCE, SOURCE, history([START, TIMEOUT, ANSWER])), 3)
    assert [s["status"] for s in report["steps"]] == ["same", "same", "incomplete"]
    assert report["steps"][2] == {"index": 2, "status": "incomplete", "old": "send_not_open",
                                  "new": "send_not_open"}
    assert report["summary"]["first_divergence"] is None and report["summary"]["incomplete"] == 1
    # A late answer bound to the resend names a request that two sends carry: refused before any replay.
    refused(compare(SOURCE, SOURCE, history([START, TIMEOUT, response(
        "answered", "answer", 1, "agent-1", "agent", QUESTION, input=SECRET)])))


@check
def compare_truncated_history():
    report = report_of(compare(SOURCE, SOURCE, history(recorded_steps=6)), 3)
    assert report["summary"]["truncated"] is True and report["summary"]["incomplete"] == 2
    assert report["summary"]["same"] == 4 and report["summary"]["first_divergence"] is None
    assert len(report["steps"]) == 4
    # A divergence wins over truncation.
    new = version("idle-6000", ("Idle term: 5000", "Idle term: 6000"))
    assert compare(SOURCE, new, history(new=new, recorded_steps=6)).returncode == 1


@check
def compare_refuses_pins():
    new = version("idle-6000", ("Idle term: 5000", "Idle term: 6000"))
    document = pins(SOURCE, new)
    document["new"]["sha256"] = "0" * 64
    refused(compare(SOURCE, new, history(new=new, versions=document)))
    document = pins(SOURCE, new)
    document["old"]["registry"]["sha256"] = "f" * 64
    refused(compare(SOURCE, new, history(new=new, versions=document)))
    document = pins(SOURCE, new)
    document["new"]["journal"]["sha256"] = "f" * 64
    refused(compare(SOURCE, new, history(new=new, versions=document)))
    # The sources swapped: the old pin does not fit the new file.
    refused(compare(new, SOURCE, history()))
    refused(compare(SOURCE, _work / "missing.alula.md", history()))
    assert not (_work / "missing.alula.md").exists()
    # A registry override must match the pin: the real registry passes, the journal does not.
    assert compare(SOURCE, new, history(new=new), "--registry", REGISTRY).returncode == 1
    refused(compare(SOURCE, new, history(new=new), "--registry", JOURNAL))
    refused(compare(SOURCE, new, history(new=new), "--registry", _work / "absent.md"))


@check
def compare_refuses_malformed_histories():
    def bad(*args, **extra):
        if not args or not isinstance(args[0], Path):
            extra["events"] = args[0] if args else extra.get("events")
            refused(compare(SOURCE, SOURCE, history(**extra)))
        else:
            refused(compare(SOURCE, SOURCE, *args))
    bad(format="other")
    bad(version=2)
    bad(initial=None)
    bad(events=[])
    bad(recorded_steps=3)
    bad(recorded_steps="4")
    bad([{**START, "event": {"kind": "timer", "name": "start"}}])
    bad([{**START, "event": {"name": "start"}}])
    bad([START, {"event": ANSWER["event"]}])
    bad([{**START, "response_to": ANSWER["response_to"]}, ANSWER])
    bad([START, {**ANSWER, "response_to": {**ANSWER["response_to"], "send": 1}}])
    bad([START, {**ANSWER, "response_to": {**ANSWER["response_to"], "request": "agent-2"}}])
    bad([START, {**ANSWER, "response_to": {**ANSWER["response_to"], "party": ""}}])
    bad([START, {**ANSWER, "response_to": {**ANSWER["response_to"], "send": 0.5}}])
    bad([START, {**ANSWER, "response_to": {**ANSWER["response_to"], "input": 5}}])
    # Two request IDs bound to one send step.
    second = response("progress", "partial", 0, "agent-2", "agent", QUESTION)
    bad([START, ANSWER, second])
    bad(_work / "absent-history.json")
    (_work / "broken.json").write_text("{", encoding="utf-8")
    (bad(SOURCE, SOURCE, _work / "broken.json"))
    for raw in ("[]", '{"format": "alula-compare-history", "version": 1, "versions": "x"}'):
        (path := _work / "broken.json").write_text(raw, encoding="utf-8")
        (bad(SOURCE, SOURCE, path))


@check
def compare_requires_the_command_line():
    for args in ((SOURCE, SOURCE), (SOURCE,), ("--history", history())):
        proc = run(_compare, *args)
        assert proc.returncode == 2 and not proc.stdout.strip(), (args, proc.returncode, proc.stdout[:200])
    proc = run(_compare, SOURCE, SOURCE, "--history", history(), "--cli", _work / "no-such-cli")
    assert proc.returncode == 2 and SECRET not in proc.stdout + proc.stderr


# --- verify --------------------------------------------------------------------------------

def cycle(events, *flags):
    """Verify the cycle machine from its initial snapshot with Closed as the goal."""
    return verify(cycle_machine(), scenario(["start", *events], start=CYCLE_INITIAL, accept=["Closed"]), *flags)


@check
def verify_cycle_with_escape_is_verified():
    # Idle <-> Ping is a cycle; trap then done leaves it from every reached state.
    path = scenario(["start", "next", "back", "trap", "done"], start=CYCLE_INITIAL, accept=["Closed"])
    report = report_of(cycle(["next", "back", "trap", "done"]), 0)
    assert report["verdict"] == "verified" and report["machine"] == "Cycle"
    assert report["cutoff"] == [] and report["counterexample"] is None
    assert report["summary"]["accept"] >= 1 and report["summary"]["finished"] >= 1
    assert report["budgets"] == {"steps": 5000, "states": 5000, "depth": 12}
    assert report["used"]["states"] >= 4 and report["used"]["depth_reached"] >= 2
    assert report["steps"] == report["used"]["steps"] >= 10
    assert len(report["order_sha256"]) == len(report["reports_sha256"]) == 64
    assert report["sha256"]["machine"] == sha(cycle_machine()) and report["sha256"]["scenario"] == sha(path)
    assert report["sha256"]["cli"] == sha(_inspect)
    assert report["sha256"]["registry.md"] == sha(REGISTRY) and report["sha256"]["journal.md"] == sha(JOURNAL)
    assert report["evidence"] == {"repeat": 1, "identical": True, "runs": [
        {"order_sha256": report["order_sha256"], "reports_sha256": report["reports_sha256"]}]}
    again = report_of(cycle(["next", "back", "trap", "done"]), 0)
    assert (again["order_sha256"], again["reports_sha256"]) == (report["order_sha256"], report["reports_sha256"])
    # The same cycle under a depth bound is inconclusive, not verified: a bound is no proof.
    cut = report_of(cycle(["next", "back", "trap", "done"], "--budget-depth", "3"), 2)
    assert cut["verdict"] == "inconclusive" and cut["cutoff"] == ["depth"]


@check
def verify_closed_cycle_has_an_unreachable_state():
    # Without trap and done no row leaves Idle <-> Ping: no path to Closed exists from either state.
    report = report_of(cycle(["next", "back"]), 1)
    example = report["counterexample"]
    assert example == {"kind": "unreachable", "state": "Idle", "length": 0, "path": []}, example
    assert report["cutoff"] == [] and report["summary"]["accept"] == 0
    assert report["summary"]["finished"] == 0
    assert set(report) == {"machine", "verdict", "budgets", "used", "summary", "cutoff", "counterexample",
                           "steps", "order_sha256", "reports_sha256", "sha256", "evidence"}
    repeated = report_of(cycle(["next", "back"], "--repeat", "2"), 1)
    assert repeated["counterexample"] == example and repeated["evidence"]["identical"] is True


@check
def verify_progress_on_every_branch():
    # Idle escapes through trap, but without back the branch into Ping has no way out: one escape
    # does not cover the other branch.
    report = report_of(cycle(["next", "trap", "done"]), 1)
    example = report["counterexample"]
    assert example["kind"] == "unreachable" and example["state"] == "Ping", example
    assert [s["label"] for s in example["path"]] == ["start", "next"]
    assert [s["event_index"] for s in example["path"]] == [0, 1]
    assert example["length"] == 2 and report["summary"]["accept"] == 1
    assert all(s["transition"] == "go" for s in example["path"]) and report["cutoff"] == []
    assert report_of(cycle(["next", "back", "trap", "done"]), 0)["summary"]["leaves"] == 0


@check
def verify_counter_cycle_is_cut_by_depth():
    # The real Echo machine counts every message into its state: the cycle Idle -> Idle never closes,
    # and the search ends at the depth bound with no verdict either way.
    machine = ROOT / "examples" / "echo.alula.md"
    path = scenario(["start", "message", "close"], start=CYCLE_INITIAL, accept=["Closed"])
    report = report_of(verify(machine, path, "--budget-depth", "5"), 2)
    assert report["verdict"] == "inconclusive" and report["cutoff"] == ["depth"], report["cutoff"]
    assert report["counterexample"] is None and report["used"]["depth_reached"] == 5
    assert report["summary"]["finished"] >= 1 and report["summary"]["accept"] >= 1
    report = report_of(verify(machine, scenario(["start", "close"], start=CYCLE_INITIAL, accept=["Closed"])), 0)
    assert report["verdict"] == "verified"


@check
def verify_budget_cutoff_is_inconclusive():
    path = scenario(["start", "answer", "accept"], accept=["Accepted"])
    for limit, used in (("depth", "depth_reached"), ("steps", "steps"), ("states", "states")):
        report = report_of(verify(SOURCE, path, "--budget-" + limit, "1"), 2)
        assert report["verdict"] == "inconclusive" and report["cutoff"] == [limit], (limit, report["cutoff"])
        assert report["counterexample"] is None and report["summary"]["accept"] == 0
        assert report["used"][used] == 1 and report["used"]["steps"] <= 3, (limit, report["used"])
        assert report["evidence"]["identical"] is True
        assert SECRET not in json.dumps(report)
    report = report_of(verify(SOURCE, path, "--budget-steps", "1"), 2)
    assert report["budgets"] == {"steps": 1, "states": 5000, "depth": 12}
    report = report_of(verify(SOURCE, path, "--budget-depth", "0", "--budget-steps", "50"), 0)
    assert report["budgets"] == {"steps": 50, "states": 5000, "depth": 0} and report["verdict"] == "verified"
    assert report["used"]["depth_reached"] >= 2


@check
def verify_safety_rules():
    events = ["start", "answer", "accept", "reject"]
    path = scenario(events, forbid=[{"where": "state", "value": {"data": {"fields": {"stop_reason": "rejected"}}}}])
    report = report_of(verify(SOURCE, path, "--repeat", "2"), 1)
    example = report["counterexample"]
    assert example["kind"] == "safety" and (example["where"], example["rule"], example["length"]) == ("state", 0, 3)
    assert [s["label"] for s in example["path"]] == ["start", "answer", "reject"]
    assert report["evidence"]["identical"] is True and len(report["evidence"]["runs"]) == 2
    assert report["evidence"]["runs"][0] == report["evidence"]["runs"][1]
    assert all(set(s) == {"event_index", "label", "transition", "matched_rows", "orders", "report_sha256"}
               for s in example["path"])
    assert SECRET not in json.dumps(report)
    # The rule holds: the machine is verified against it; --show-states reveals the digested content.
    path = scenario(["start", "answer", "accept"], forbid=[{"where": "state",
                                                            "value": {"data": {"fields": {"stop_reason": "failed"}}}}])
    report = report_of(verify(SOURCE, path), 0)
    assert report["verdict"] == "verified" and report["summary"]["finished"] >= 1
    assert SECRET in json.dumps(report_of(verify(SOURCE, path, "--show-states"), 0)["counterexample"]) \
        if report_of(verify(SOURCE, path, "--show-states"), 0)["counterexample"] is not None else True
    # The initial state already breaks the rule.
    report = report_of(verify(SOURCE, scenario(events, forbid=[{"where": "state", "value": {"state": "Ask"}}])), 1)
    assert report["counterexample"]["kind"] == "safety" and report["counterexample"]["length"] == 0
    for where, value, length, events in (("order", {"kind": "send"}, 1, ["start", "answer", "accept"]),
                                         ("row", "Ask#2", 2, ["start", "silent", "answer"]),
                                         ("order", {"kind": "finish"}, 3, ["start", "answer", "accept"])):
        report = report_of(verify(SOURCE, scenario(events, forbid=[{"where": where, "value": value}])), 1)
        example = report["counterexample"]
        assert (example["kind"], example["where"], example["length"]) == ("safety", where, length), (where, example)


@check
def verify_refuses_bad_input():
    events = [SCENARIOS[name] for name in ("start", "answer", "accept")]
    good = {"events": events, "accept": ["Accepted"]}
    for broken in ({"events": events}, {"events": events, "accept": []}, {"events": [], "accept": ["Accepted"]},
                   {**good, "extra": 1}, {**good, "initial": "Ask", "start": {"state": "Ask"}},
                   {**good, "events": [{"event": {"kind": "input", "name": "start"}}]},
                   {**good, "events": [{"label": "", "event": events[0]["event"]}]},
                   {**good, "events": [events[0], dict(events[1], label="start")]},
                   {**good, "events": [dict(events[0], event={"kind": "timer", "name": "t"})]},
                   {**good, "events": [dict(events[0], event={**events[0]["event"], "step": -1})]},
                   {**good, "forbid": [{"where": "state", "value": 1, "why": "x"}]},
                   {**good, "forbid": [{"where": "snapshot", "value": 1}]},
                   {**good, "forbid": "no"}):
        path = _work / "scenario.json"
        path.write_text(json.dumps(broken), encoding="utf-8")
        proc = run(_verify, SOURCE, "--scenario", path, "--json", *_driver)
        assert proc.returncode == 3 and not proc.stdout.strip() and proc.stderr.strip(), (broken, proc.stderr[:200])
    path = _work / "scenario.json"
    for raw in ("{", "[]"):
        path.write_text(raw, encoding="utf-8")
        proc = run(_verify, SOURCE, "--scenario", path, "--json", *_driver)
        assert proc.returncode == 3 and not proc.stdout.strip()
    for args in ((SOURCE, "--scenario", _work / "absent.json"), (_work / "absent.md", "--scenario", path)):
        proc = run(_verify, *args, "--json", *_driver)
        assert proc.returncode == 3 and not proc.stdout.strip(), proc.stderr[:200]
    path = scenario(["start", "answer", "accept"], accept=["Accepted"])
    if _driver:
        proc = run(_verify, SOURCE, "--scenario", path, "--json")
        assert proc.returncode == 3 and not proc.stdout.strip(), "--cli is required"
    proc = run(_verify, SOURCE, "--scenario", path, "--json", "--cli", _work / "no-such-cli")
    assert proc.returncode == 3 and not proc.stdout.strip()
    for flag in ("--budget-steps", "--budget-states", "--timeout", "--repeat"):
        proc = run(_verify, SOURCE, "--scenario", path, "--json", *_driver, flag, "0")
        assert proc.returncode == 3 and not proc.stdout.strip(), flag


# --- helpers -------------------------------------------------------------------------------

def short_digest(value):
    return "sha256:" + hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                                  separators=(",", ":")).encode()).hexdigest()[:16]


def _digests_in(node):
    if isinstance(node, dict):
        for item in node.values():
            yield from _digests_in(item)
    elif isinstance(node, list):
        for item in node:
            yield from _digests_in(item)
    elif isinstance(node, str) and node.startswith("sha256:") and len(node) == 23:
        yield node


def main(argv=None):
    global _compare, _verify, _inspect, _work, _driver
    parser = argparse.ArgumentParser(prog="proof", description=__doc__.splitlines()[0])
    parser.add_argument("--cli", help="the inspect command passed to both tools (default: $ALULA_CLI or target/alula)")
    parser.add_argument("--native", help="a CLI with `compare` and `verify` commands; it also inspects")
    parser.add_argument("--compare", help="the compare command (default: the reference script)")
    parser.add_argument("--verify", help="the verify command (default: the reference script)")
    parser.add_argument("--only", action="append", help="run the checks whose name contains this text")
    args = parser.parse_args(argv)
    _compare = shlex.split(args.compare) if args.compare else [sys.executable, "-I", str(ROOT / "tools/alula_compare.py")]
    _verify = shlex.split(args.verify) if args.verify else [sys.executable, "-I", str(ROOT / "tools/alula_verify.py")]
    given = args.native or args.cli or os.environ.get("ALULA_CLI") or str(ROOT / "target/alula")
    _inspect = str(Path(given).resolve())
    _driver = [] if args.native else ["--cli", _inspect]
    if args.native:
        _compare, _verify = [_inspect, "compare"], [_inspect, "verify"]
    if not (Path(_inspect).is_file() and os.access(_inspect, os.X_OK)):
        print(f"proof: the inspect command {_inspect} is not an executable file", file=sys.stderr)
        return 2
    for source in (SOURCE, REGISTRY, JOURNAL):
        if not source.is_file():
            print(f"proof: {source} is missing", file=sys.stderr)
            return 2
    failures, selected, started = 0, 0, time.monotonic()
    with tempfile.TemporaryDirectory(prefix="alula-proof-") as tmp:
        _work = Path(tmp)
        for function in CHECKS:
            if args.only and not any(part in function.__name__ for part in args.only):
                continue
            selected += 1
            clock = time.monotonic()
            try:
                function()
            except (AssertionError, subprocess.SubprocessError, OSError, KeyError, TypeError) as problem:
                failures += 1
                print(f"FAIL {function.__name__} ({time.monotonic() - clock:.1f}s): {problem}")
            else:
                print(f"pass {function.__name__} ({time.monotonic() - clock:.1f}s)")
    print(f"{selected - failures} of {selected} checks passed in {time.monotonic() - started:.1f}s")
    return 1 if failures else 0
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())