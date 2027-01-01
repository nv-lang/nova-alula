"""Offline audit of results preserved by commands.py. Nothing is launched, no
live binary, checkout or NOVA_HOME is read: every fact comes from the saved
reference commands and the evidence directory.

Usage: python3 -IB audit_commands.py EVIDENCE_DIR CHECK_DIR
"""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tomllib

IDENTITY_SHA = "f09dccf4609c67f022208f387737ebc9620683942e261e4e0acdd33c864e8dea"
COMMANDS_SHA = "29be05800ac8b4e3930164992b39965ca7dcb489c5ec175b3ac7de0d38d957e5"
SLOT_SHA = "d8ecb2c7c7eaf177eec40aa4008eb08488946c0d688790b2be3bef4fc804fb12"
NOVA_SHA = "c7f0ed5af3ffc7ddba9b2a6ac56cba7ccc669796f9a1a66307ee70ace9ddbe77"
LIMITS = dict(timeout_ms=3600000, stdout_limit=65536, stderr_limit=65536)
PATH_SET = "/usr/bin:/bin"
# Cases 1 and 3 need the original Git checkout and are never replayed here.
CASES = [i for i in range(1, 15) if i not in (1, 3)]
PREPARE = ["prepare", "check_plan.alula.md", "--id", "checkN", "--registry", "registry.md",
           "--config", "executor.toml", "--input", "input.json"]

failures = []


def sha(data):
    return sha256(data).hexdigest()


def need(cond, what):
    if not cond:
        failures.append(what)


def read(path):
    need(path.is_file() and not path.is_symlink(), f"not a regular evidence file: {path}")
    return path.read_bytes()


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON field")
    return result


def launches(text):
    """Same parser as targeted.launches, over text already read."""
    started, pending = [], {}
    for line in text.splitlines():
        resumed = re.fullmatch(r"(\d+)\s+<\.\.\. execve resumed>(.*)", line)
        if resumed:
            need(resumed[1] in pending, "orphan resumed exec")
            line = pending.pop(resumed[1], "") + resumed[2]
        if not re.search(r"\bexecve(at)?\(", line):
            continue
        if line.endswith(" <unfinished ...>"):
            pid = line.split()[0]
            need(pid not in pending and "execve(" in line, "unfinished exec line: " + line)
            pending[pid] = line.removesuffix(" <unfinished ...>")
            continue
        match = re.match(r'\d+\s+execve\("([^"]+)", (\[.*\]),.*?= (-?\d+)$', line)
        if not match:
            failures.append("unparsed exec: " + line)
            continue
        started.append((match[1], match[2], int(match[3])))
    need(not pending, "trace ends with unfinished execve: %s" % list(pending))
    return started


def audit_case(case, i, words, cli_paths, expected_unit):
    name = f"check{i}"
    need(case.name == name and not case.is_symlink(), f"case {i}: directory {case}")
    slot, nova = words[0], words[2]
    package = case / "packed"

    # The profile written by the probe, and the grant it was packed into.
    owner = json.loads(read(case / "owner.json"), object_pairs_hook=unique)
    got = owner.get("grants", {}).get(name, {})
    need(owner.get("version") == 2 and owner.get("plan_id") == name and owner.get("checks") == [name]
         and set(owner.get("grants", {})) == {name} and owner.get("limits") == LIMITS
         and isinstance(owner.get("folder"), str) and owner["folder"].startswith("/"),
         f"{name}: owner.json shape")
    # Program, argv and environment are pinned to the reference command.
    need(got.get("program") == slot and got.get("argv") == words[1:] and got.get("stdin") == "",
         f"{name}: owner.json program/argv pin")
    env = got.get("env", {})
    need(set(env) == {"set"} and set(env["set"]) == {"PATH", "NOVA_HOME"}, f"{name}: grant env keys")
    need(env.get("set", {}).get("PATH") == PATH_SET, f"{name}: granted PATH")
    home = Path(env.get("set", {}).get("NOVA_HOME", ""))
    need(env.get("set", {}).get("NOVA_HOME") == str(case.parent / "home"),
         f"{name}: granted NOVA_HOME {home}")

    grants = json.loads(read(package / "grant.json"), object_pairs_hook=unique)
    packed = grants.get("grants", {}).get(name, {})
    need(packed.get("program_sha256") == SLOT_SHA, f"{name}: slot checksum")
    need(grants.get("version") == 1 and set(grants.get("grants", {})) == {name}, f"{name}: grant.json grants")
    need({k: packed.get(k) for k in ("program", "argv", "stdin", "env")} ==
         {k: got.get(k) for k in ("program", "argv", "stdin", "env")}, f"{name}: packed grant differs")
    need(packed.get("program") == slot and packed.get("argv") == words[1:], f"{name}: packed program/argv pin")
    need(packed.get("folder") == owner.get("folder"), f"{name}: grant folder")
    plan = json.loads(read(package / "input.json"), object_pairs_hook=unique)
    need(plan.get("plan_id") == name and [c["fields"]["grant"] for c in plan.get("checks", [])] == [name]
         and plan["checks"][0]["$record"] == "Check", f"{name}: input.json")
    fields = plan["checks"][0]["fields"]
    need((fields.get("program"), fields.get("argv"), fields.get("folder"), fields.get("stdin")) ==
         (slot, words[1:], owner.get("folder"), ""), f"{name}: input.json program/argv pin")
    need(grants.get("plan") == {"field": "checks", "input_sha256": sha(read(package / "input.json"))},
         f"{name}: grant plan digest")
    config = tomllib.loads(read(package / "executor.toml").decode())
    need(all(config.get(k) == v for k, v in LIMITS.items()), f"{name}: executor.toml limits {config.get('timeout_ms')}")
    need(config.get("authority") == str(package) and config.get("grant_sha256") == sha(read(package / "grant.json")),
         f"{name}: executor.toml authority/grant digest")
    need(read(case / "pack.out") == (config["grant_sha256"] + "\n").encode()
         and not read(case / "prepare.out"), f"{name}: pack/prepare receipt")

    # Traces and outputs of the four CLI invocations.
    traces = {}
    for label in ("pack", "prepare", "first", "repeat"):
        trace, out, err = case / label, case / (label + ".out"), case / (label + ".err")
        if not (trace.is_file() and out.is_file() and err.is_file()):
            failures.append(f"{name}: missing {label} trace/out/err")
            return
        need(not trace.is_symlink() and not out.is_symlink() and not err.is_symlink(), f"{name}: {label} is a symlink")
        traces[label] = launches(trace.read_text())
    for label in ("pack", "prepare", "repeat"):
        need(len(traces[label]) == 1 and traces[label][0][2] == 0,
             f"{name}: {label} must be exactly one successful launch, got {traces[label]}")
    need(len(traces["first"]) >= 1 and traces["first"][0][2] == 0, f"{name}: first resume CLI launch")
    # This frozen Linux toolchain runs clang, ld and exactly one unit. A
    # different toolchain requires its own reference, not a wider wildcard.
    programs = [call[0] for call in traces["first"]]
    need(programs[1:3] == [slot, nova] and programs.count(programs[0]) == 1,
         f"{name}: first resume launch order or extra CLI exec")
    unit = expected_unit.decode().split()[1].rsplit("/", 1)[-1]
    extra = [path for path in programs[3:] if path not in ("/usr/bin/clang", "/usr/bin/ld")]
    need(len(extra) == 1 and re.fullmatch(r"/tmp/nova-slot\.[^/]+/[0-9a-f]+-nova_tests/t-[0-9a-f]+/"
                                          + re.escape(unit), extra[0]) and traces["first"][-1][2] == 0
         and programs[-1] == extra[0], f"{name}: first exec set or test unit")
    cli_paths.update(c[0] for t in traces.values() for c in t[:1])
    for label, args in [("pack", ["pack-checks", str(case / "owner.json"), str(package)]),
                        ("prepare", [name if a == "checkN" else a for a in PREPARE]),
                        ("first", ["resume", name]), ("repeat", ["resume", name])]:
        calls = traces[label]
        need(calls and json.loads(calls[0][1]) == [calls[0][0], *args], f"{name}: {label} CLI argv")
    slot_calls = [(json.loads(c[1]), c[2]) for c in traces["first"] if c[0] == slot]
    nova_calls = [(json.loads(c[1]), c[2]) for c in traces["first"] if c[0] == nova]
    need(slot_calls == [(words, 0)], f"{name}: slot argv/exit, got {slot_calls}")
    need(nova_calls == [(words[2:], 0)], f"{name}: nova argv/exit, got {nova_calls}")
    first_out = read(case / "first.out")
    need(read(case / "repeat.out") == first_out and read(case / "first.err") == read(case / "repeat.err"),
         f"{name}: repeat answer differs from first")

    # The answer: a nonempty PASS unit, totals, hex, and the journal.
    lines = first_out.splitlines()
    need(len(lines) == 3 and lines[:2] == [f"instance {name}".encode(), b"finished Passed"],
         f"{name}: first stdout lines {lines[:2]}")
    if len(lines) < 3:
        return
    record = json.loads(lines[2], object_pairs_hook=unique)
    report = record["fields"]
    need(record["$record"] == "PlanResult" and report["fingerprint"] == plan["fingerprint"]
         and report["reason"] == "", f"{name}: wrong report identity")
    need(report["plan_id"] == name and len(report["results"]) == report["total"] == 1,
         f"{name}: report plan/total")
    entry = report["results"][0]
    check = entry["fields"]
    outcome = check["outcome"]
    need(entry["$record"] == "CheckResult" and check["grant"] == check["name"] == name
         and check["ordinal"] == 1 and outcome["$variant"] == "ProcessResult"
         and outcome["name"] == "Completed", f"{name}: wrong outcome identity")
    result = outcome["fields"]
    need(type(result["code"]) is int and result["code"] == 0, f"{name}: outcome code {result['code']}")
    inst = package / ".alula" / name
    journal = inst / "inst.journal"
    if not journal.is_file():
        failures.append(f"{name}: no journal")
        return
    recorded = read(journal)
    need(recorded.count(b"admit process-") == 1 and b"process-2" not in recorded
         and recorded.count(b"done process-1 exit1 ") == 1, f"{name}: journal admissions")
    refs = ["0"]
    for stream in ("stdout", "stderr"):
        data = read(inst / f"inst.process-1.{stream}.v1")
        need(result[stream + "_truncated"] is False and len(data) == result[stream + "_total"],
             f"{name}: {stream} total")
        need(data.hex() == result[stream + "_hex"], f"{name}: {stream} hex")
        refs.extend([str(len(data)), str(len(data)), sha(data)])
        if stream == "stdout":
            head = data.splitlines()[:1]
            unit = head[0][5:].decode(errors="replace").strip() if head and head[0].startswith(b"PASS ") else ""
            need(data.startswith(b"PASS ") and unit != "", f"{name}: stdout is not a PASS unit: {head}")
            need(data.splitlines()[-1] == b"PASS: 1  FAIL: 0", f"{name}: summary line")
            need(head == [expected_unit], f"{name}: unexpected compilation unit")
    need(("done process-1 exit1 " + ":".join(refs)).encode() in recorded.splitlines(),
         f"{name}: journal done line")


def audit(evidence, check_dir):
    failures.clear()
    need(sha(read(check_dir / "identity")) == IDENTITY_SHA, "identity digest")
    need(read(check_dir / "identity").splitlines()[4] == f"{SLOT_SHA}\t{NOVA_SHA}".encode(), "program pins")
    commands = [read(check_dir / f"{i}.command") for i in range(1, 15)]
    need(sha(b"".join(commands)) == COMMANDS_SHA, "command digest")
    need(all(c.count(b"\n") == 1 and c.endswith(b"\n") for c in commands), "command shape")
    need({p.name for p in evidence.iterdir() if p.name.startswith("check")} == {f"check{i}" for i in CASES}, "case directories")
    cli_paths = set()
    for i in CASES:
        raw = commands[i - 1]
        words = raw.decode().rstrip("\n").split("\t")
        need(words[1] == "--targeted" and words[3] == "test" and len(words) >= 5, f"check{i}: command shape")
        case = evidence / f"check{i}"
        if not case.is_dir():
            failures.append(f"missing check{i}")
            continue
        try:
            audit_case(case, i, words, cli_paths, read(check_dir / f"{i}.log").splitlines()[0])
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            failures.append(f"check{i}: incomplete or invalid evidence ({type(error).__name__})")
    need(len(cli_paths) == 1, f"one CLI path across all traces, got {sorted(cli_paths)}")
    print("CLI", next(iter(cli_paths), "unknown"), "SHA256 not checkable offline (no live binary read)")
    print("NOVA_SHA", NOVA_SHA, "SLOT_SHA", SLOT_SHA, "reference pins only")
    print("cases", len(CASES), "failures", len(failures))
    for line in failures:
        print("FAIL", line)
    return 1 if failures else 0


def main(argv):
    if not __debug__ or len(argv) != 3:
        sys.exit("python3 -IB audit_commands.py EVIDENCE_DIR CHECK_DIR")
    evidence, check_dir = (Path(p).resolve(strict=True) for p in argv[1:])
    need(evidence.is_dir() and check_dir.is_dir(), "arguments must be directories")
    return audit(evidence, check_dir)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
