"""Compare two pinned machine versions on one recorded event history (Python stdlib only).

Run from the repository root:
    python3 -I tools/alula_compare.py OLD NEW --history FILE [--cli PATH] [--registry PATH] [--values]

The history is the versioned JSON document of probes/compare/README.md. Every step is replayed with
`alula inspect --json` on both versions from the same initial snapshot. A response, refusal, progress
or expiry is fed to a version only when that version's own replay has sent the request the history
observed, to the same party with the same input, and nobody has consumed it since. A step without that
evidence is incomplete for that version: the event is not fed, the replay of that version stops there,
and the step counts as incomplete, not as a divergence.

`recorded_steps` is the length of the real run the history was cut from; a shorter `events` list is a
truncated history and counts as incomplete.

Exit codes: 0 same, 1 divergent, 2 refused (usage, history, pin), 3 same so far but incomplete evidence.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

FORMAT = "alula-compare-history"
VERSION = 1
KINDS = ("input", "progress", "answered", "refused", "expired")
# The events that answer an open request; progress does not close it.
REQUEST_KINDS = ("progress", "answered", "refused", "expired")
TERMINAL_KINDS = ("answered", "refused", "expired")
FIELDS = ("transition", "matched_rows", "planned_orders", "after")
# Values under these keys carry payloads; they are digested unless --values is given.
PAYLOAD_KEYS = ("request", "signal", "input", "params", "text", "data", "content", "value", "prompt")
REPORT_KEYS = ("machine", "transition", "before", "after", "matched_rows", "planned_orders")


class Refused(Exception):
    """The comparison cannot start: the history, a pin or the command line is wrong."""


def digest(data):
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def file_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def redact(value):
    if isinstance(value, dict):
        return {key: (digest(item) if key in PAYLOAD_KEYS else redact(item)) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def load_history(path):
    """Check the document and return it; raise Refused with the first problem found."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as problem:
        raise Refused(f"history is not a readable JSON document: {problem}") from problem
    if not isinstance(document, dict):
        raise Refused("history is not a JSON object")
    if document.get("format") != FORMAT or document.get("version") != VERSION:
        raise Refused(f"history format must be {FORMAT} version {VERSION}")
    if not isinstance(document.get("versions"), dict):
        raise Refused("versions must be an object")
    for name in ("old", "new"):
        version = document.get("versions", {}).get(name)
        # The source file is the positional argument; `source` is only its label in the document.
        if not isinstance(version, dict) or "source" in version and not isinstance(version["source"], str):
            raise Refused(f"versions.{name} must be an object with an optional source label and a sha256")
        pin = version.get("sha256")
        if not isinstance(pin, str) or len(pin) != 64 or any(c not in "0123456789abcdef" for c in pin):
            raise Refused(f"versions.{name}.sha256 must be a lowercase hex digest of the source file")
        for side in ("registry", "journal"):
            if side in version:
                entry = version[side]
                if (not isinstance(entry, dict) or not isinstance(entry.get("path"), str)
                        or not isinstance(entry.get("sha256"), str)):
                    raise Refused(f"versions.{name}.{side} needs a path and a sha256")
    if not isinstance(document.get("initial"), dict):
        raise Refused("initial snapshot is missing")
    events = document.get("events")
    if not isinstance(events, list) or not events:
        raise Refused("events must be a non-empty list")
    recorded = document.get("recorded_steps", len(events))
    if type(recorded) is not int or recorded < len(events):
        raise Refused("recorded_steps must be an integer not less than the number of events")
    bound, opened = {}, {}
    for index, step in enumerate(events):
        where = f"events[{index}]"
        if not isinstance(step, dict) or not isinstance(step.get("event"), dict):
            raise Refused(f"{where} needs an event object")
        event = step["event"]
        if event.get("kind") not in KINDS or not isinstance(event.get("name"), str):
            raise Refused(f"{where}.event needs a kind among {', '.join(KINDS)} and a name")
        binding = step.get("response_to")
        if event["kind"] not in REQUEST_KINDS:
            if binding is not None:
                raise Refused(f"{where}: an {event['kind']} event carries no response_to")
            continue
        if not isinstance(binding, dict):
            raise Refused(f"{where}: a {event['kind']} event needs response_to with the observed send")
        for key in ("request", "party", "input"):
            if not isinstance(binding.get(key), str):
                raise Refused(f"{where}.response_to.{key} is missing")
        sent = binding.get("send")
        if type(sent) is not int or not 0 <= sent < index:
            raise Refused(f"{where}.response_to.send must be the index of an earlier step")
        if binding["request"] != event.get("request"):
            raise Refused(f"{where}: the event names another request than the observed send")
        if not binding["request"] or not binding["party"]:
            raise Refused(f"{where}: request and party must be nonempty")
        if opened.setdefault(binding["request"], sent) != sent:
            raise Refused(f"{where}: request already bound to another send")
        # One planned send answers to exactly one request ID.
        if bound.setdefault(binding["send"], binding["request"]) != binding["request"]:
            raise Refused(f"{where}: step {binding['send']} is already bound to another request")
    return document


def resolve_versions(document, sources, registry_override, history_dir):
    """Check the pins of the given sources; raise Refused on any mismatch."""
    resolved = {}
    for name in ("old", "new"):
        version = document["versions"][name]
        source = Path(sources[name])
        try:
            actual = file_digest(source)
        except OSError as problem:
            raise Refused(f"versions.{name}: cannot read the source: {problem.strerror}") from problem
        if actual != version["sha256"]:
            raise Refused(f"versions.{name}: the source has sha256 {actual}, the history pins {version['sha256']}")
        entry = {"source": str(source.resolve()), "sha256": actual}
        if "registry" in version:
            pinned = version["registry"]
            path = Path(registry_override) if registry_override is not None else history_dir / pinned["path"]
            try:
                actual = file_digest(path)
            except OSError as problem:
                raise Refused(f"versions.{name}.registry: cannot read: {problem.strerror}") from problem
            if actual != pinned["sha256"]:
                raise Refused(f"versions.{name}.registry: the file has sha256 {actual}, the history pins "
                              f"{pinned['sha256']}")
            entry["registry"] = {"path": str(path.resolve()), "sha256": actual}
        elif registry_override is not None:
            try:
                entry["registry"] = {"path": str(Path(registry_override).resolve()),
                                     "sha256": file_digest(registry_override)}
            except OSError as problem:
                raise Refused(f"cannot read the registry: {problem.strerror}") from problem
        if "journal" in version:
            pinned = version["journal"]
            path = history_dir / pinned["path"]
            try:
                actual = file_digest(path)
            except OSError as problem:
                raise Refused(f"versions.{name}.journal: cannot read: {problem.strerror}") from problem
            if actual != pinned["sha256"]:
                raise Refused(f"versions.{name}.journal: the file has sha256 {actual}, the history pins "
                              f"{pinned['sha256']}")
            entry["journal"] = {"path": str(path.resolve()), "sha256": actual}
        resolved[name] = entry
    return resolved


def inspect(cli, version, snapshot, event, work):
    command = [str(cli), "inspect", version["source"], str(snapshot), str(event), "--json"]
    for side in ("registry", "journal"):
        if side in version:
            command += [f"--{side}", version[side]["path"]]
    try:
        proc = subprocess.run(command, cwd=work, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as problem:
        raise Refused(f"cannot run the inspect command: {problem}") from problem
    if proc.returncode != 0:
        return None, f"inspect_exit_{proc.returncode}"
    try:
        report = json.loads(proc.stdout)
    except ValueError:
        return None, "inspect_output_not_json"
    if (not isinstance(report, dict) or any(key not in report for key in REPORT_KEYS)
            or not isinstance(report["planned_orders"], list)
            or any(not isinstance(order, dict) for order in report["planned_orders"])):
        return None, "inspect_report_incomplete"
    return report, None


def replay(cli, version, document, work):
    """Replay the history on one version; return per-step results and reasons.

    `open_sends` holds the sends this replay has planned and not yet cancelled or terminally answered;
    `consumed` the requests whose terminal response was already fed. A response is fed only to the
    send step the history names, when that step planned exactly one send, to the observed party with
    the observed input, and the request was not consumed.
    """
    snapshot_path = work / "snapshot.json"
    event_path = work / "event.json"
    snapshot = document["initial"]
    open_sends, consumed, results = [], set(), []
    for index, step in enumerate(document["events"]):
        binding = step.get("response_to")
        if binding is not None:
            sent = [send for send in open_sends if send["step"] == binding["send"]]
            reason = None
            if not sent:
                reason = "send_not_open"
            elif len(sent) > 1:
                reason = "send_ambiguous"
            elif (sent[0]["party"] != binding["party"] or sent[0]["input"] != binding["input"]):
                reason = "send_changed"
            elif binding["request"] in consumed:
                reason = "request_consumed"
            if reason:
                results.append({"index": index, "status": "incomplete", "reason": reason})
                break
            if step["event"]["kind"] in TERMINAL_KINDS:
                open_sends.remove(sent[0])
                consumed.add(binding["request"])
        snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
        event_path.write_text(json.dumps(step["event"]), encoding="utf-8")
        report, problem = inspect(cli, version, snapshot_path, event_path, work)
        if report is None:
            results.append({"index": index, "status": "incomplete", "reason": problem})
            break
        for order in report["planned_orders"]:
            if order.get("kind") == "send":
                open_sends.append({"step": index, "party": order.get("party"), "input": order.get("input")})
            elif order.get("kind") == "cancel":
                open_sends = [send for send in open_sends if send["party"] != order.get("party")]
        snapshot = report["after"]
        results.append({"index": index, "status": "replayed", "report": report})
    return results


def compare(document, old, new):
    """Build the comparison of two replays; the caller decides the exit code."""
    steps, divergences = [], []
    for index, step in enumerate(document["events"]):
        before = old[index] if index < len(old) else None
        after = new[index] if index < len(new) else None
        entry = {"index": index}
        if any(r is None or r["status"] != "replayed" for r in (before, after)):
            entry["status"] = "incomplete"
            for name, result in (("old", before), ("new", after)):
                entry[name] = "not_reached" if result is None else result.get("reason", "replayed")
        else:
            changed = [field for field in FIELDS if before["report"][field] != after["report"][field]]
            if changed:
                entry["status"] = "divergent"
                entry["fields"] = changed
                divergences.append({"step": index, "fields": changed,
                                    **{f: {"old": before["report"][f], "new": after["report"][f]} for f in changed}})
            else:
                entry["status"] = "same"
        steps.append(entry)
    effects = {name: [{"step": r["index"], "orders": r["report"]["planned_orders"], "transition":
                       r["report"]["transition"]} for r in replayed if r["status"] == "replayed"]
               for name, replayed in (("old", old), ("new", new))}
    return {
        "format": "alula-compare-report", "version": VERSION,
        "machine": {name: next((r["report"]["machine"] for r in replayed if r["status"] == "replayed"), None)
                    for name, replayed in (("old", old), ("new", new))},
        "steps": steps,
        "effects": effects,
        "parties": {name: sorted({o["party"] for e in effect for o in e["orders"] if o.get("kind") == "send"})
                    for name, effect in effects.items()},
        "summary": {
            "steps": len(steps),
            "compared": sum(1 for s in steps if s["status"] in ("same", "divergent")),
            "same": sum(1 for s in steps if s["status"] == "same"),
            "divergent": len(divergences),
            "incomplete": sum(1 for s in steps if s["status"] == "incomplete")
            + document.get("recorded_steps", len(steps)) - len(steps),
            "first_divergence": divergences[0] if divergences else None,
            "truncated": len(steps) < document.get("recorded_steps", len(steps)),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="alula_compare", description=__doc__.splitlines()[0])
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--history", required=True)
    parser.add_argument("--cli", default="alula", help="the alula executable (default: alula on PATH)")
    parser.add_argument("--registry", help="use one registry for both versions, respecting all pins")
    parser.add_argument("--values", action="store_true", help="print payload values instead of digests")
    args = parser.parse_args(argv)
    try:
        # The command runs with a private working directory; resolve the CLI against the caller's one.
        given = Path(args.cli)
        cli = str(given.resolve()) if given.exists() else shutil.which(args.cli)
        if cli is None or not os.access(cli, os.X_OK):
            raise Refused(f"the inspect command {args.cli} is not an executable")
        document = load_history(args.history)
        history_dir = Path(args.history).resolve().parent
        if args.registry is not None and not Path(args.registry).is_file():
            raise Refused("the registry is not a readable file")
        versions = resolve_versions(document, {"old": args.old, "new": args.new}, args.registry, history_dir)
        with tempfile.TemporaryDirectory(prefix="alula-compare-") as tmp:
            replays = {}
            for name in ("old", "new"):
                work = Path(tmp) / name
                work.mkdir()
                replays[name] = replay(cli, versions[name], document, work)
        if resolve_versions(document, {"old": args.old, "new": args.new}, args.registry, history_dir) != versions:
            raise Refused("comparison inputs changed during replay")
    except Refused as problem:
        print(f"alula_compare: {problem}", file=sys.stderr)
        return 2
    report = compare(document, replays["old"], replays["new"])
    report["versions"] = versions
    report["values"] = "plain" if args.values else "digested"
    print(json.dumps(report if args.values else redact(report), indent=2, sort_keys=True, ensure_ascii=False))
    if report["summary"]["divergent"]:
        return 1
    return 3 if report["summary"]["incomplete"] or report["summary"]["truncated"] else 0


if __name__ == "__main__":
    sys.exit(main())
