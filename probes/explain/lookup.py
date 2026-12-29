"""Explain one step of a recorded history: which earlier steps caused its facts, and what the
history cannot show (Python stdlib only).

Run from the repository root:
    python3 -I probes/explain/lookup.py --history FILE --side old|new --step N [--cli PATH]

Task 183, `explain` over a history. The history is the document of probes/compare/README.md: the
machines are the pinned sources of the history, the facts are the events. The tool replays the
steps 0..N with the real `alula inspect --json` and `alula explain --json` in a private temporary
directory, offline; nothing is sent and no file of the history, a source or a registry changes.

The report answers three questions about step N.

  Why the row was chosen. `checks` is the list of explain: for every row its outcome. `chosen`,
  `guard_true`, `guard_false` and `guard_error` mean the condition was evaluated; `pattern_false`
  (the event did not fit) and `skipped` (an earlier row already decided) mean it was not; `no_row`
  means no row of that list matched. A condition that was not evaluated is neither true nor false:
  those rows are repeated in `not_evaluated` so that they are never read as a false condition.

  Where the facts came from. `causes` names, for the state, every datum and counter and the input,
  the step of the history after which it has the value the target step reads (`created` when that
  step met no such fact: the start makes the data), or `initial` when it was in the first snapshot
  and no step of the history set it. For a response, the request and the
  step that sent it. Values are never printed: names, states and step indexes only.

  What the history cannot show. `gaps` lists: facts of the first snapshot that no step of the
  history set (`fact_before_history`); a history shorter than the real run (`history_truncated`);
  conditions not evaluated (`condition_not_evaluated`) or evaluated with an error
  (`condition_error`); a target that is not reached (`not_reached`), with `response_unbound` and
  the reason of alula_compare when its response has no planned send.

When steps of the history carry `recorded` with the state the real run reached (`"recorded":
{"state": "Review"}`), the replay of every step up to N is compared with it: a difference is a
`decision_mismatch` and the exit code is 1. Without `recorded` the verification says so.

Exit codes: 0 explained and no gap, 1 the replay differs from the recorded run, 2 refused (history,
pin, command line), 3 explained with gaps or not reached. The report is JSON on stdout and holds no
payload.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import alula_compare  # noqa: E402

FORMAT = "alula-explain-lookup"
VERSION = 1
EVALUATED = ("chosen", "guard_true", "guard_false", "guard_error")
SIDES = ("old", "new")


def fields_of(snapshot):
    """The flat name -> value map of a snapshot: its state and every field of input and data."""
    flat = {"state": snapshot.get("state")}
    for key in ("input", "data"):
        block = snapshot.get(key)
        if isinstance(block, dict) and isinstance(block.get("fields"), dict):
            for name, value in block["fields"].items():
                flat[f"{key}.{name}"] = value
    return flat


def explain(cli, version, snapshot, event, work):
    """Run `alula explain --json` on one step; return its report or a reason."""
    command = [str(cli), "explain", version["source"], str(snapshot), str(event), "--json"]
    for side in ("registry", "journal"):
        if side in version:
            command += [f"--{side}", version[side]["path"]]
    try:
        proc = subprocess.run(command, cwd=work, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as problem:
        return None, f"explain_failed: {problem}"
    if proc.returncode != 0:
        return None, f"explain_exit_{proc.returncode}"
    try:
        report = json.loads(proc.stdout)
    except ValueError:
        return None, "explain_output_not_json"
    if not isinstance(report, dict) or not isinstance(report.get("checks"), list):
        return None, "explain_report_incomplete"
    return report, None


def replay_to(cli, version, document, target, work):
    """Replay steps 0..target with the binding rules of alula_compare; return per-step results."""
    snapshot_path, event_path = work / "snapshot.json", work / "event.json"
    snapshot = document["initial"]
    open_sends, consumed, results = [], set(), []
    for index, step in enumerate(document["events"][:target + 1]):
        binding = step.get("response_to")
        if binding is not None:
            sent = [send for send in open_sends if send["step"] == binding["send"]]
            reason = None
            if not sent:
                reason = "send_not_open"
            elif len(sent) > 1:
                reason = "send_ambiguous"
            elif sent[0]["party"] != binding["party"] or sent[0]["input"] != binding["input"]:
                reason = "send_changed"
            elif binding["request"] in consumed:
                reason = "request_consumed"
            if reason:
                results.append({"index": index, "status": "incomplete", "reason": reason, "binding": True})
                break
            if step["event"]["kind"] in alula_compare.TERMINAL_KINDS:
                open_sends.remove(sent[0])
                consumed.add(binding["request"])
        snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
        event_path.write_text(json.dumps(step["event"]), encoding="utf-8")
        report, problem = alula_compare.inspect(cli, version, snapshot_path, event_path, work)
        explained, second = (None, None) if problem else explain(cli, version, snapshot_path, event_path, work)
        if problem or second:
            results.append({"index": index, "status": "incomplete", "reason": problem or second})
            break
        for order in report["planned_orders"]:
            if order.get("kind") == "send":
                open_sends.append({"step": index, "party": order.get("party"), "input": order.get("input")})
            elif order.get("kind") == "cancel":
                open_sends = [send for send in open_sends if send["party"] != order.get("party")]
        snapshot = report["after"]
        results.append({"index": index, "status": "replayed", "report": report, "explained": explained,
                        "binding": binding})
    return results


def lookup(document, results, target):
    """Build the report of the target step from the replay of steps 0..target; return it and the code."""
    step = document["events"][target]
    entry = {"format": FORMAT, "version": VERSION, "step": target,
             "event": {"kind": step["event"]["kind"], "name": step["event"]["name"]}}
    last = results[-1] if results else None
    if last is None or last["index"] != target or last["status"] != "replayed":
        reason = last.get("reason") if last else "not_reached"
        entry["status"] = "not_reached"
        entry["reason"] = reason
        entry["gaps"] = [{"kind": "response_unbound" if last and last.get("binding") else "not_reached",
                          "reason": reason, "step": last["index"] if last else None}]
        return entry, 3
    report, explained = last["report"], last["explained"]
    initial = document["initial"]
    # Each fact before the target step: the latest earlier step after which it has this value.
    earlier = results[:-1]
    flat_before = fields_of(earlier[-1]["report"]["after"]) if earlier else fields_of(initial)
    initial_names = fields_of(initial)
    causes, gaps = [], []
    for name, value in flat_before.items():
        origin = next((r["index"] for r in reversed(earlier)
                       if fields_of(r["report"]["before"]).get(name, object()) != value), None)
        if origin is not None:
            # A fact the step met absent was made by it (the start of the machine makes the data).
            kind = "step" if name in fields_of(results[origin]["report"]["before"]) else "created"
        elif name in initial_names:
            origin, kind = "initial", "snapshot"
            if name != "state":
                gaps.append({"kind": "fact_before_history", "fact": name})
        else:
            origin, kind = earlier[0]["index"] if earlier else target, "machine_initial"
        causes.append({"fact": name, "origin": origin, "origin_kind": kind})
    if step.get("response_to") is not None:
        causes.append({"fact": "request", "origin": step["response_to"]["send"], "origin_kind": "step",
                       "party": step["response_to"]["party"]})
    # A row that was not evaluated is not a gap: the decision is complete without it. It is listed
    # apart so that it is never read as a false condition.
    checks = explained["checks"]
    not_evaluated = [{"row": c["row"], "outcome": c["outcome"]} for c in checks if c["outcome"] not in EVALUATED + ("no_row",)]
    gaps.extend({"kind": "condition_error", "row": c["row"]} for c in checks if c["outcome"] == "guard_error")
    recorded = document.get("recorded_steps", len(document["events"]))
    if recorded > len(document["events"]):
        gaps.append({"kind": "history_truncated", "recorded_steps": recorded, "events": len(document["events"])})
    mismatches = []
    for r in results:
        want = document["events"][r["index"]].get("recorded")
        if isinstance(want, dict) and "state" in want and want["state"] != r["report"]["after"]["state"]:
            mismatches.append({"step": r["index"], "recorded": want["state"], "replayed": r["report"]["after"]["state"]})
    entry.update({
        "status": "explained",
        "machine": report["machine"],
        "before": report["before"]["state"], "after": report["after"]["state"], "transition": report["transition"],
        "matched_rows": report["matched_rows"],
        "checks": checks,
        "not_evaluated": not_evaluated,
        "planned_orders": [o["kind"] for o in report["planned_orders"]],
        "causes": causes,
        "gaps": gaps,
        "verification": {"recorded": any(isinstance(s.get("recorded"), dict) for s in document["events"]),
                         "mismatches": mismatches},
    })
    return entry, 1 if mismatches else 3 if gaps else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="alula_explain_lookup", description=__doc__.splitlines()[0])
    parser.add_argument("--history", required=True)
    parser.add_argument("--side", choices=SIDES, default="old")
    parser.add_argument("--step", required=True, type=int, help="the index of the step to explain")
    parser.add_argument("--cli", default="alula", help="the alula executable (default: alula on PATH)")
    args = parser.parse_args(argv)
    try:
        given = Path(args.cli)
        cli = str(given.resolve()) if given.exists() else shutil.which(args.cli)
        if cli is None or not os.access(cli, os.X_OK):
            raise alula_compare.Refused(f"the alula command {args.cli} is not an executable")
        document = alula_compare.load_history(args.history)
        history_dir = Path(args.history).resolve().parent
        if not 0 <= args.step < len(document["events"]):
            raise alula_compare.Refused(f"--step must be an index among 0..{len(document['events']) - 1}")
        # Both machines come from the history; neither is given on the command line.
        for side in SIDES:
            if not isinstance(document["versions"][side].get("path"), str):
                raise alula_compare.Refused(f"versions.{side}.path is missing in the history")
        sources = {side: history_dir / document["versions"][side]["path"] for side in SIDES}
        versions = alula_compare.resolve_versions(document, sources, None, history_dir)
        with tempfile.TemporaryDirectory(prefix="alula-lookup-") as tmp:
            results = replay_to(cli, versions[args.side], document, args.step, Path(tmp))
        if alula_compare.resolve_versions(document, sources, None, history_dir) != versions:
            raise alula_compare.Refused("lookup inputs changed during replay")
    except alula_compare.Refused as problem:
        print(f"alula_explain_lookup: {problem}", file=sys.stderr)
        return 2
    report, code = lookup(document, results, args.step)
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
