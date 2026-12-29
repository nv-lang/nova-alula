"""Read the declarations of a machine of Alula and of a host registry from their files (stdlib only).

The reader keeps names, kinds and types. It never keeps values of data, inputs or requests, so a
report built from it carries no payload. A table that is absent is an empty list; a source in the
JSON tree form is not read here: the caller decides what that means for its report.
"""
import re

FENCE = re.compile(r"```[a-zA-Z]*\n(.*?)```", re.S)
TOOL_LINE = re.compile(r"^(?P<name>[^(]+?)\((?P<params>[^)]*)\)\s+(?P<clazz>pure|volatile|acting)"
                       r"(?:\s*->\s*(?P<result>.+?))?\s*$")


# The kind of a party keeps the word of the source; the Russian words are brought to the English ones
# so that a Russian source and its English twin build the same requirement.
KINDS = {"агент": "agent", "человек": "human", "процесс": "process", "сервис": "service", "таймер": "timer",
         "машина": "machine", "свободный_ввод": "free_input"}


def _cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table(text, title):
    """Rows of the first table under the heading `title`, as lists of cells without the header."""
    match = re.search(rf"^##\s+{re.escape(title)}\s*$", text, re.M)
    if match is None:
        return []
    rows = []
    for line in text[match.end():].splitlines()[1:]:
        if line.startswith("#"):
            break
        if line.startswith("|") and not re.match(r"^\|\s*-", line):
            rows.append(_cells(line))
    return rows[1:] if rows else []


def _blocks(text, title):
    match = re.search(rf"^##\s+{re.escape(title)}\s*$", text, re.M)
    if match is None:
        return ""
    rest = text[match.end():]
    end = re.search(r"^##\s", rest, re.M)
    rest = rest[:end.start()] if end else rest
    return "\n".join(block.group(1) for block in FENCE.finditer(rest))


def _is_markdown(text):
    return text.lstrip().startswith("#") and "alula_version" in text[:600]


def parse_machine(text):
    """Return parties, tools and data of a machine source; raise ValueError for a tree or a non-source."""
    if not _is_markdown(text):
        raise ValueError("the source is not a file of Alula in the table form")
    parties = [{"name": c[0], "id": c[1], "kind": KINDS.get(c[2], c[2]), "signals": c[6], "counter": c[7]}
               for c in _table(text, "Parties") + _table(text, "Стороны") if len(c) >= 8]
    tools = []
    for line in _blocks(text, "Tools").splitlines() + _blocks(text, "Инструменты").splitlines():
        match = TOOL_LINE.match(line.strip())
        if match:
            tools.append({"name": match["name"], "class": match["clazz"], "result": match["result"] or None})
    data = [{"name": c[0], "type": c[1], "initial": c[2]}
            for c in _table(text, "Data") + _table(text, "Данные") if len(c) >= 3]
    return {"parties": parties, "tools": tools, "data": data}


def parse_registry(text):
    """Return services and tool metadata of a host registry."""
    services = [{"id": c[0], "input": c[1], "result": c[2]} for c in _table(text, "Services") if len(c) >= 3]
    tools = [{"name": c[0], "reads": c[1], "writes": c[2]}
             for c in _table(text, "Tool metadata") if len(c) >= 3]
    return {"services": services, "tools": tools}


def defect_tools(orders):
    """Names of the tools that inspect could not answer in a step (`machine_defect` after `primitive_failed`)."""
    names = []
    for order in orders:
        if order.get("kind") != "journal" or order.get("code") != "machine_defect":
            continue
        params = order.get("params")
        message = next((p.get("value") for p in params if isinstance(p, dict) and p.get("name") == "message"), "") \
            if isinstance(params, list) else str(params)
        match = re.search(r"the host has no answer for the tool (\S+)", message)
        if match:
            names.append(match.group(1))
    return names
