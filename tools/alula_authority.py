"""Compare the authority the host must hold for two pinned machine versions on one recorded history.

Run from the repository root:
    python3 -I tools/alula_authority.py OLD NEW --history FILE [--cli PATH] [--registry PATH]

Task 183, `compare --history`: the needed authorities. The history is the document of
probes/compare/README.md; the replay is the one of tools/alula_compare.py (`alula inspect --json`,
offline, nothing is sent). From the replayed orders and the declarations of each version the tool
builds the set of what the host must be allowed to do, and prints the difference between the sets.

A requirement is one of:
  party     a request to a party: its id, its kind, the service record it resolves to, the idle terms
  service   a service record of the registry: id, input type, result type
  tool      a declared tool: class and the hidden reads and writes of the registry
  journal   a journal code the replay wrote
  timer     an idle term above zero of a sent request
  cancel    the cancellation of the request of a party
  finish    the end of the machine: a response or a refusal

`steps` lists the steps of the history that exercised the requirement; an empty list means the
version declares it and this history never reached it. The tool calls are never shown by `inspect`:
a step that ends with `machine_defect` because the host has no answer names its tool, and the
report says that the requirement exists but the offline replay cannot exercise it.

Exit codes: 0 the authority is the same, 1 it differs, 2 refused (as in alula_compare), 3 no
difference in the replayed part but the evidence is incomplete. The report has no payload: only
names, kinds, types and codes.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))

import alula_compare  # noqa: E402
import alula_markdown  # noqa: E402

FORMAT = "alula-authority-report"
VERSION = 1
DETAIL = {"party": ("party_kind", "service", "idle_terms"), "service": ("input", "result"),
          "tool": ("class", "reads", "writes"), "journal": (), "timer": ("party", "idle_term"),
          "cancel": ("party",), "finish": ("failure",)}


def key_of(requirement):
    return json.dumps([requirement["kind"], requirement["id"]], ensure_ascii=False)


def _add(found, requirement, step):
    key = key_of(requirement)
    entry = found.setdefault(key, dict(requirement, steps=[]))
    if step is not None and step not in entry["steps"]:
        entry["steps"].append(step)
    for field, value in requirement.items():
        if field in ("id", "steps"):
            continue
        if field == "idle_terms":
            entry[field] = sorted(set(entry[field]) | set(value))
        else:
            entry[field] = value
    return entry


def requirements(replayed, machine, registry):
    """Build the requirement set of one version from its replay and its declarations."""
    found = {}
    parties = {party["id"]: party for party in machine["parties"]} if machine else {}
    services = {service["id"]: service for service in registry["services"]} if registry else {}
    metadata = {tool["name"]: tool for tool in registry["tools"]} if registry else {}
    # Declared by the source: every party and every tool.
    for party in machine["parties"] if machine else []:
        service = services.get(party["id"]) if party["kind"] == "service" else None
        _add(found, {"kind": "party", "id": party["id"], "party_kind": party["kind"],
                     "service": party["id"] if service else None, "idle_terms": []}, None)
        if party["kind"] == "service":
            _add(found, {"kind": "service", "id": party["id"],
                         "input": service["input"] if service else None,
                         "result": service["result"] if service else None,
                         "registry_missing": service is None}, None)
    for tool in machine["tools"] if machine else []:
        hidden = metadata.get(tool["name"], {})
        _add(found, {"kind": "tool", "id": tool["name"], "class": tool["class"],
                     "reads": hidden.get("reads", "—"), "writes": hidden.get("writes", "—"),
                     "registry_missing": tool["name"] not in metadata and bool(registry)}, None)
    # Exercised by the replayed orders.
    for result in replayed:
        if result["status"] != "replayed":
            continue
        step = result["index"]
        for order in result["report"]["planned_orders"]:
            kind = order.get("kind")
            if kind == "send":
                party = parties.get(order.get("party"), {})
                term = order.get("idle_term", 0) or 0
                service = party.get("kind") == "service"
                _add(found, {"kind": "party", "id": order.get("party"), "party_kind": party.get("kind"),
                             "service": order.get("party") if service else None,
                             "idle_terms": [term]}, step)
                if service:
                    record = services.get(order["party"], {})
                    _add(found, {"kind": "service", "id": order["party"], "input": record.get("input"),
                                 "result": record.get("result"),
                                 "registry_missing": order["party"] not in services}, step)
                if term > 0:
                    _add(found, {"kind": "timer", "id": f"{order['party']}:{term}", "party": order["party"],
                                 "idle_term": term}, step)
            elif kind == "cancel":
                _add(found, {"kind": "cancel", "id": order.get("party"), "party": order.get("party")}, step)
            elif kind == "journal":
                _add(found, {"kind": "journal", "id": order.get("code")}, step)
            elif kind == "finish":
                _add(found, {"kind": "finish", "id": "refusal" if order.get("failure") else "response",
                             "failure": order.get("failure")}, step)
        for name in alula_markdown.defect_tools(result["report"]["planned_orders"]):
            tool = next((t for t in machine["tools"] if t["name"] == name), None) if machine else None
            if tool is not None:
                entry = key_of({"kind": "tool", "id": name})
                if entry in found:
                    found[entry].setdefault("steps", []).append(step)
                    found[entry]["offline"] = "no_host_answer"
    return found


def diff(old, new):
    """Changes between two requirement sets, split by the evidence the history has for them."""
    changes = {"exercised": {"added": [], "removed": [], "changed": []},
               "declared": {"added": [], "removed": [], "changed": []}}
    for key in sorted(set(old) | set(new)):
        before, after = old.get(key), new.get(key)
        scope = "exercised" if before and before["steps"] or after and after["steps"] else "declared"
        if before is None:
            changes[scope]["added"].append(after)
        elif after is None:
            changes[scope]["removed"].append(before)
        else:
            for field in DETAIL[after["kind"]]:
                if before.get(field) != after.get(field):
                    changes[scope]["changed"].append({"requirement": json.loads(key), "field": field,
                                                      "old": before.get(field), "new": after.get(field)})
            if ("offline" in before) != ("offline" in after):
                changes[scope]["changed"].append({"requirement": json.loads(key), "field": "offline",
                                                  "old": before.get("offline"), "new": after.get("offline")})
    return changes


def table_changes(old, new, fields):
    name = "id" if old and "id" in old[0] else "name"
    before = {row[name]: row for row in old} if old else {}
    after = {row[name]: row for row in new} if new else {}
    return {"added": sorted(set(after) - set(before)), "removed": sorted(set(before) - set(after)),
            "changed": sorted(key for key in set(before) & set(after)
                              if any(before[key].get(f) != after[key].get(f) for f in fields))}


def read_side(version):
    try:
        machine = alula_markdown.parse_machine(version["source_text"])
    except ValueError as problem:
        machine = None
        note = str(problem)
    else:
        note = None
    try:
        registry = alula_markdown.parse_registry(version["registry_text"]) if version.get("registry_text") else None
    except (OSError, ValueError) as problem:
        raise alula_compare.Refused(f"cannot read the registry: {problem}") from problem
    return machine, registry, note


def main(argv=None):
    parser = argparse.ArgumentParser(prog="alula_authority", description=__doc__.splitlines()[0])
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--history", required=True)
    parser.add_argument("--cli", default="alula", help="the alula executable (default: alula on PATH)")
    parser.add_argument("--registry", help="use one registry for both versions, respecting all pins")
    args = parser.parse_args(argv)
    try:
        given = Path(args.cli)
        cli = str(given.resolve()) if given.exists() else shutil.which(args.cli)
        if cli is None or not os.access(cli, os.X_OK):
            raise alula_compare.Refused(f"the inspect command {args.cli} is not an executable")
        document = alula_compare.load_history(args.history)
        history_dir = Path(args.history).resolve().parent
        if args.registry is not None and not Path(args.registry).is_file():
            raise alula_compare.Refused("the registry is not a readable file")
        sources = {"old": args.old, "new": args.new}
        versions = alula_compare.resolve_versions(document, sources, args.registry, history_dir)
        with_inputs = {}
        for name, version in versions.items():
            try:
                source_text = Path(version["source"]).read_text(encoding="utf-8")
                registry_text = Path(version["registry"]["path"]).read_text(encoding="utf-8") if "registry" in version else ""
            except (OSError, ValueError) as problem:
                raise alula_compare.Refused(f"versions.{name}: cannot read: {problem}") from problem
            with_inputs[name] = dict(version, source_text=source_text, registry_text=registry_text)
        with tempfile.TemporaryDirectory(prefix="alula-authority-") as tmp:
            replays = {}
            for name in ("old", "new"):
                work = Path(tmp) / name
                work.mkdir()
                replays[name] = alula_compare.replay(cli, versions[name], document, work)
        if alula_compare.resolve_versions(document, sources, args.registry, history_dir) != versions:
            raise alula_compare.Refused("comparison inputs changed during replay")
    except alula_compare.Refused as problem:
        print(f"alula_authority: {problem}", file=sys.stderr)
        return 2
    sides, notes = {}, {}
    for name in ("old", "new"):
        machine, registry, note = read_side(with_inputs[name])
        notes[name] = note
        sides[name] = {"requirements": requirements(replays[name], machine, registry),
                       "machine": machine, "registry": registry}
    incomplete = {}
    for name, replayed in replays.items():
        reasons = [r for r in replayed if r["status"] != "replayed"]
        incomplete[name] = reasons[0]["reason"] if reasons else None
    truncated = len(document["events"]) < document.get("recorded_steps", len(document["events"]))
    changes = diff(sides["old"]["requirements"], sides["new"]["requirements"])
    registry_changed = sides["old"]["registry"] != sides["new"]["registry"]
    changed = any(part for group in changes.values() for part in group.values())
    offline = {name: [{"tool": r["id"], "steps": r["steps"]} for r in side["requirements"].values()
                      if r.get("offline")]
               for name, side in sides.items()}
    report = {
        "format": FORMAT, "version": VERSION,
        "machine": {name: next((r["report"]["machine"] for r in replays[name] if r["status"] == "replayed"), None)
                    for name in ("old", "new")},
        "versions": versions,
        "source_notes": {name: note for name, note in notes.items() if note},
        "required": {name: [sides[name]["requirements"][key] for key in sorted(sides[name]["requirements"])]
                     for name in ("old", "new")},
        "changes": changes,
        "registry": {"changed": registry_changed,
                     "services": table_changes(sides["old"]["registry"]["services"] if sides["old"]["registry"] else None,
                                               sides["new"]["registry"]["services"] if sides["new"]["registry"] else None,
                                               ("input", "result")),
                     "tools": table_changes(sides["old"]["registry"]["tools"] if sides["old"]["registry"] else None,
                                            sides["new"]["registry"]["tools"] if sides["new"]["registry"] else None,
                                            ("reads", "writes"))},
        "offline_unavailable": {name: entries for name, entries in offline.items() if entries},
        "incomplete": {"old": incomplete["old"], "new": incomplete["new"], "truncated": truncated,
                       # A requirement missing on a side whose replay stopped may only be unreached.
                       "removals_proven": not any(incomplete.values()) and not truncated},
        "summary": {
            "changed": changed,
            "added": sum(len(g["added"]) for g in changes.values()),
            "removed": sum(len(g["removed"]) for g in changes.values()),
            "modified": sum(len(g["changed"]) for g in changes.values()),
            "evidence": "complete" if not any(incomplete.values()) and not truncated else "incomplete",
        },
    }
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    if changed:
        return 1
    return 3 if report["summary"]["evidence"] == "incomplete" else 0


if __name__ == "__main__":
    sys.exit(main())
