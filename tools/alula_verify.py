"""Bounded offline exploration of an Alula machine over a finite event scenario.

The driver runs only `alula inspect --json`, which plans effects without sending
them, and explores sequences of the reusable scenario events breadth-first under
explicit budgets. It reports `verified`, `violated` (with a stable minimal
counterexample), `inconclusive` (a budget cut the search before it closed) or
`error`. See probes/verify/README.md.
"""
import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

REPORT_KEYS = {"machine", "transition", "before", "after", "matched_rows", "planned_orders"}
WHERE = {"state": "after", "order": "planned_orders", "row": "matched_rows"}
VERDICT_EXIT = {"error": 3, "verified": 0, "violated": 1, "inconclusive": 2}


class UsageError(Exception):
    """Invalid invocation, scenario, machine, snapshot or event."""


class ExploreError(Exception):
    """The CLI failed or behaved unexpectedly during exploration."""


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def contains(haystack, fragment):
    """Recursive subset match: every key, index or scalar of the fragment must hold."""
    if isinstance(fragment, dict):
        return isinstance(haystack, dict) and all(
            key in haystack and contains(haystack[key], item) for key, item in fragment.items()
        )
    if isinstance(fragment, list):
        return (
            isinstance(haystack, list) and len(haystack) == len(fragment)
            and all(contains(item, part) for item, part in zip(haystack, fragment))
        )
    return type(haystack) is type(fragment) and haystack == fragment


def load_scenario(path):
    try:
        scenario = json.loads(Path(path).read_text())
    except (OSError, ValueError) as problem:
        raise UsageError(f"cannot read scenario {path}: {problem}")
    if not isinstance(scenario, dict):
        raise UsageError("scenario must be a JSON object")
    if set(scenario) - {"initial", "start", "events", "forbid", "accept"}:
        raise UsageError("unknown scenario field")
    if "initial" in scenario and "start" in scenario:
        raise UsageError("choose either initial or start")
    events = scenario.get("events")
    if not isinstance(events, list) or not events:
        raise UsageError("scenario requires a nonempty events list")
    parsed, labels = [], set()
    for index, entry in enumerate(events):
        if not isinstance(entry, dict):
            raise UsageError(f"event #{index} must be an object")
        event = entry.get("event", entry)
        label = entry.get("label", f"event-{index}")
        if not isinstance(event, dict) or not {"kind", "name"} <= set(event):
            raise UsageError(f"event #{index} must be an event object with kind and name")
        if not isinstance(label, str) or not label or label in labels:
            raise UsageError(f"event #{index} needs a unique nonempty label")
        if (event["kind"] not in ("input", "answered", "refused", "progress", "expired")
                or not isinstance(event["name"], str) or not event["name"]
                or any(not isinstance(event.get(key, ""), str) for key in ("input", "id", "trace"))
                or any(type(event.get(key, 0)) is not int or not 0 <= event.get(key, 0) < 2**63
                       for key in ("step", "at"))
                or event.get("request") is not None and (not isinstance(event["request"], str) or not event["request"])):
            raise UsageError(f"invalid event #{index}")
        labels.add(label)
        parsed.append((label, event))
    if not isinstance(scenario.get("forbid", []), list):
        raise UsageError("forbid must be a list")
    checks = []
    for index, check in enumerate(scenario.get("forbid", [])):
        if not isinstance(check, dict) or sorted(check) != ["value", "where"] or not isinstance(check["where"], str) or check["where"] not in WHERE:
            raise UsageError(f"forbid #{index} must be {{where: state|order|row, value: fragment}}")
        checks.append((check["where"], check["value"]))
    accept = scenario.get("accept")
    if accept is not None and (not isinstance(accept, list) or not accept
                               or not all(isinstance(name, str) for name in accept)):
        raise UsageError("accept must be a nonempty list of state names")
    if not checks and not accept:
        raise UsageError("at least one safety rule or goal is required")
    start = scenario.get("start", {
        "state": scenario.get("initial"), "started": False, "input": None, "data": None,
    })
    if not isinstance(start, dict) or not isinstance(state_name(start), str):
        raise UsageError("scenario requires a start snapshot or an initial state name")
    return {"events": parsed, "forbid": checks, "accept": accept, "start": start}


def state_name(snapshot):
    state = snapshot.get("state") if isinstance(snapshot, dict) else None
    if isinstance(state, dict):
        state = state.get("state")
    return state if isinstance(state, str) else None


def check_forbidden(checks, report):
    """First forbidden fragment present in the step's state, planned orders or matched rows."""
    for i, (where, value) in enumerate(checks):
        if any(contains(target, value) for target in ([report[WHERE[where]]] if where == "state" else report[WHERE[where]])):
            return {"where": where, "rule": i}
    return None


def step(cli, machine, registry, work, snapshot, event, timeout):
    """One offline evaluation. Only the `inspect` subcommand is ever invoked."""
    snapshot_file, event_file = work / "snapshot.json", work / "event.json"
    snapshot_file.write_text(json.dumps(snapshot))
    event_file.write_text(json.dumps(event))
    files = {path.name: path.read_bytes() for path in work.iterdir()}
    command = [str(cli), "inspect", str(machine), str(snapshot_file), str(event_file), "--json"]
    if registry is not None:
        command += ["--registry", str(registry)]
    try:
        proc = subprocess.run(command, cwd=work, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ExploreError(f"inspect timed out after {timeout}s on {event.get('kind')}:{event.get('name')}")
    except OSError as problem:
        raise ExploreError(f"cannot run {cli}: {problem}")
    if proc.returncode != 0:
        raise ExploreError(
            f"inspect exited {proc.returncode} on {event.get('kind')}:{event.get('name')} "
            f"(stderr sha256 {digest(proc.stderr)[:16]}, {len(proc.stderr)} bytes)")
    if {path.name: path.read_bytes() for path in work.iterdir()} != files:
        raise ExploreError("inspect changed files in its working directory")
    try:
        report = json.loads(proc.stdout)
    except ValueError:
        raise ExploreError("inspect printed invalid JSON")
    if not isinstance(report, dict) or not REPORT_KEYS <= set(report) or not isinstance(report["planned_orders"], list) \
            or not isinstance(report["matched_rows"], list) or not isinstance(report["after"], dict):
        raise ExploreError("inspect report is missing required fields")
    return report


def explore(cli, machine, registry, scenario, budgets, timeout, show_states):
    events, accept = scenario["events"], scenario["accept"]
    start = scenario["start"]
    if isinstance(start.get("state"), dict):
        start = start["state"]
    origin = digest(start)
    frontier = deque([origin])
    states, parents, depth = {origin: start}, {origin: None}, {origin: 0}
    reverse, targets, terminals = {}, set(), set()
    order_digest, reports_digest = hashlib.sha256(), hashlib.sha256()
    cutoff, summary = [], {"accept": 0, "finished": 0, "leaves": 0}
    used = {"steps": 0, "states": 1, "depth_reached": 0}
    machine_name = None

    def trace(key):
        path = []
        while parents[key] is not None:
            key, edge = parents[key]
            path.append(edge)
        return list(reversed(path))

    def unsafe(rule, path):
        return {"kind": "safety", "where": rule["where"], "rule": rule["rule"],
                "length": len(path), "path": path}

    violation = check_forbidden(scenario["forbid"], {"after": start, "matched_rows": [], "planned_orders": []})
    example = unsafe(violation, []) if violation else None
    with tempfile.TemporaryDirectory(prefix="alula-verify-") as tmp:
        if example is not None or (accept and state_name(start) in accept):
            # Validate an initially decisive snapshot against the real machine.
            # The resulting transition is outside the search and is discarded.
            validation = step(cli, machine, registry, Path(tmp), start, events[0][1], timeout)
            machine_name = validation["machine"]
        while frontier and example is None:
            here = frontier.popleft()
            snapshot = states[here]
            if accept and state_name(snapshot) in accept:
                targets.add(here)
                continue
            if here in terminals:
                continue
            if budget_depth_reached(depth[here], budgets["depth"]):
                note_cutoff(cutoff, "depth")
                continue
            moves = 0
            for index, (label, event) in enumerate(events):
                if used["steps"] >= budgets["steps"]:
                    note_cutoff(cutoff, "steps")
                    break
                report = step(cli, machine, registry, Path(tmp), snapshot, event, timeout)
                used["steps"] += 1
                machine_name = report["machine"]
                order_digest.update(digest([snapshot, event, report]).encode())
                reports_digest.update(digest(report).encode())
                edge = trace_entry((index, label, event, report), show_states)
                violation = check_forbidden(scenario["forbid"], report)
                if violation:
                    example = unsafe(violation, trace(here) + [edge])
                    break
                after = report["after"]
                finished = any(o["kind"] == "finish" for o in report["planned_orders"])
                # Completion is a property of the transition. A stay with a
                # finish order differs from an ordinary stay in the same state.
                key = ("terminal:" if finished else "") + digest(after)
                if key != here:
                    moves += 1
                if key not in states:
                    if len(states) >= budgets["states"]:
                        note_cutoff(cutoff, "states")
                        continue
                    states[key], parents[key], depth[key] = after, (here, edge), depth[here] + 1
                    used["states"] = len(states)
                    used["depth_reached"] = max(used["depth_reached"], depth[key])
                    frontier.append(key)
                reverse.setdefault(key, set()).add(here)
                if finished:
                    terminals.add(key)
            if not moves:
                summary["leaves"] += 1
            if "steps" in cutoff:
                break

    summary.update(accept=len(targets), finished=len(terminals))
    # CTL AG EF accept on the closed scenario graph. A possible escape is
    # weaker than eventual progress under every fair execution.
    if accept and not cutoff and example is None:
        reachable, pending = set(targets), deque(targets)
        while pending:
            for prev in reverse.get(pending.popleft(), ()):
                if prev not in reachable:
                    reachable.add(prev)
                    pending.append(prev)
        bad = next((key for key in states if key not in reachable), None)
        if bad is not None:
            example = {"kind": "unreachable", "state": state_name(states[bad]),
                       "length": depth[bad], "path": trace(bad)}
    return {"machine": machine_name,
            "verdict": "violated" if example else "inconclusive" if cutoff else "verified",
            "budgets": budgets, "used": used, "summary": summary, "cutoff": cutoff,
            "counterexample": example, "steps": used["steps"],
            "order_sha256": order_digest.hexdigest(), "reports_sha256": reports_digest.hexdigest()}


def budget_depth_reached(depth, limit):
    return limit > 0 and depth >= limit


def note_cutoff(cutoff, reason):
    if reason not in cutoff:
        cutoff.append(reason)


def trace_entry(entry, show_states):
    index, label, event, report = entry
    out = {
        "event_index": index, "label": label, "transition": report["transition"],
        "matched_rows": report["matched_rows"],
        "orders": [{"kind": order["kind"], **({"party": order["party"]} if "party" in order else {})}
                   for order in report["planned_orders"]],
        "report_sha256": digest(report),
    }
    if show_states:
        out["event"], out["state"] = event, report["after"]
    return out


def verify(*, cli, machine, scenario_file, registry, budgets, timeout, repeat, show_states):
    """Load the scenario, explore it `repeat` times and compare the evidence digests."""
    machine, cli = Path(machine).resolve(), Path(cli).resolve()
    registry = Path(registry).resolve() if registry is not None else None
    for path, role in [(machine, "machine"), (cli, "cli")] + ([(registry, "registry")] if registry else []):
        if not path.is_file():
            raise UsageError(f"{role} is not a file: {path}")
    inputs = {"machine": machine, "cli": cli, "scenario": Path(scenario_file)}
    if registry:
        inputs["registry"] = registry
    for name in ("registry.md", "journal.md"):
        if (machine.parent / name).is_file():
            inputs[name] = machine.parent / name
    def pins():
        return {key: hashlib.sha256(file.read_bytes()).hexdigest() for key, file in inputs.items()}
    initial = pins()
    scenario = load_scenario(scenario_file)
    runs = [explore(cli, machine, registry, scenario, budgets, timeout, show_states) for _ in range(repeat)]
    if pins() != initial:
        raise ExploreError("verification inputs changed")
    result = runs[0]
    result["sha256"] = initial
    digests = [{"order_sha256": run["order_sha256"], "reports_sha256": run["reports_sha256"]} for run in runs]
    evidence = {"repeat": repeat, "identical": all(item == digests[0] for item in digests), "runs": digests}
    if not evidence["identical"]:
        result["verdict"] = "error"
        result["error"] = "repeated exploration produced different evidence"
    result["evidence"] = evidence
    return result


def text_report(result):
    lines = [f"machine {result['machine']}: {result['verdict']}",
             f"steps {result['steps']}, states {result['used']['states']}, depth reached {result['used']['depth_reached']}"]
    if result["summary"]["accept"]:
        lines.append(f"accept states reached {result['summary']['accept']}")
    example = result.get("counterexample")
    if result["cutoff"]:
        cut = "search also cut by" if example else "inconclusive: cut by"
        lines.append(f"{cut} " + ", ".join(result["cutoff"]) + " budget")
    if example:
        detail = f"{example['kind']}"
        if example["kind"] == "safety":
            detail += f": forbidden rule {example['rule']} in {example['where']}"
        elif example["kind"] == "unreachable":
            detail += f": no path to a goal from {example['state']}"
        lines.append(f"counterexample ({detail}), length {example['length']}")
        for item in example.get("path", []):
            lines.append(f"  {item['label']}: {item['transition']}, rows {item['matched_rows']}, "
                         f"orders {[order['kind'] for order in item['orders']]}")
    lines.append(f"repeat evidence identical: {result['evidence']['identical']} ({result['evidence']['repeat']} runs)")
    if result["verdict"] == "error":
        lines.append(result["error"])
    return "\n".join(lines)


def positive(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer")
    if value <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return value


def depth_limit(text):
    """Depth budget; zero alone means no depth limit."""
    if text == "0":
        return 0
    return positive(text)


class _Parser(argparse.ArgumentParser):
    """Usage failures exit 3, leaving exit 2 for an inconclusive exploration."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(3, f"{self.prog}: error: {message}\n")


def build_parser():
    parser = _Parser(prog="alula_verify", description=__doc__.splitlines()[0])
    parser.add_argument("--cli", required=True, help="path to the alula executable")
    parser.add_argument("machine", help="checked Alula source file or compiled tree")
    parser.add_argument("--scenario", required=True, help="finite scenario: events, start, optional accept and forbid")
    parser.add_argument("--registry", help="host registry passed to inspect")
    parser.add_argument("--budget-steps", type=positive, default=5000, help="inspect calls (default 5000)")
    parser.add_argument("--budget-states", type=positive, default=5000, help="distinct states (default 5000)")
    parser.add_argument("--budget-depth", type=depth_limit, default=12, help="events per path; 0 disables the limit")
    parser.add_argument("--timeout", type=positive, default=60, help="seconds per inspect call (default 60)")
    parser.add_argument("--repeat", type=positive, default=1, help="explorations to compare (default 1)")
    parser.add_argument("--show-states", action="store_true", help="include event and state contents in the counterexample")
    parser.add_argument("--json", action="store_true", help="emit the report as JSON")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    budgets = {"steps": args.budget_steps, "states": args.budget_states, "depth": args.budget_depth}
    kwargs = dict(cli=args.cli, machine=args.machine, scenario_file=args.scenario, registry=args.registry,
                  budgets=budgets, timeout=args.timeout, repeat=args.repeat, show_states=args.show_states)
    try:
        result = verify(**kwargs)
    except (UsageError, OSError) as problem:
        print(f"alula_verify: {problem}", file=sys.stderr)
        return 3
    except ExploreError as problem:
        print(f"alula_verify: {problem}", file=sys.stderr)
        return 3
    print(json.dumps(result, indent=2, sort_keys=True) if args.json else text_report(result))
    return VERDICT_EXIT[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
