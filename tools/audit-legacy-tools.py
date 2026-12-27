#!/usr/bin/env python3
"""Locate uses of the standard legacy host bindings in compiled Alula trees."""
import argparse
import json
from pathlib import Path

TARGETS = {
    "read_file": ("Files", "read"), "write_file": ("Files", "write"),
    "move_file": ("Files", "move"), "delete_file": ("Files", "delete"),
    "file_exists": ("Files", "exists"), "list_dir": ("Files", "list"),
    "start_process": ("Process", "StartIt"), "stop_process": ("Process", "StopIt"),
    "process_running": ("Process", "StateOf"), "run_command": ("Process", "RunIt"),
    "acquire_lock": ("Reservation", "take"), "parse_agent": ("Agent", "call"),
    "sha256": ("Pure library", "sha256"),
}


def audit(tree, bindings):
    if tree.get("kind") != "machine" or tree.get("alula_version") not in {"0.35", "0.36"}:
        raise ValueError("expected a compiled 0.35 or 0.36 machine")
    declared = {item["name"] for item in tree.get("primitives", [])}
    local_names = {item["name"] for item in tree.get("definitions", [])}
    mapped = declared.intersection(bindings.keys()) - local_names

    def visit(node, path):
        if isinstance(node, dict):
            if node.get("op") == "lit":
                return
            action = node.get("do") == "call"
            name = node.get("primitive") if action else node.get("fn") if node.get("op") == "call" else None
            if isinstance(name, str) and name in mapped:
                family, operation = TARGETS[bindings[name]]
                yield dict(pointer=path, name=name, family=family, operation=operation,
                           context="action" if action else "expression")
            for key, value in node.items():
                yield from visit(value, path + "/" + key.replace("~", "~0").replace("/", "~1"))
        elif isinstance(node, list):
            for i, value in enumerate(node):
                yield from visit(value, f"{path}/{i}")

    yield from visit(tree, "")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bindings", required=True, type=Path,
                        help="JSON object mapping confirmed host names to standard legacy names")
    parser.add_argument("trees", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        bindings = json.loads(args.bindings.read_text(encoding="utf-8"))
        if not isinstance(bindings, dict) or any(
            not isinstance(v, str) or v not in TARGETS for v in bindings.values()
        ):
            raise ValueError("bindings must map names to known legacy tools")
        for path in args.trees:
            tree = json.loads(path.read_text(encoding="utf-8"))
            for entry in audit(tree, bindings):
                print(json.dumps(dict(file=str(path), **entry), ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
