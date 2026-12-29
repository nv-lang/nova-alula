"""The crash matrix of tasks 183 and 192 over the existing probes: record, replay, mutate.

    python3 -EsB tools/fault_matrix.py record --cli PATH --out probes/faults/scenarios/NAME.json
    python3 -EsB tools/fault_matrix.py replay  probes/faults/scenarios/NAME.json [--cli PATH]
    python3 -EsB tools/fault_matrix.py mutate  probes/faults/scenarios/NAME.json --checker "CHECKER {file}"

The matrix is real processes: `probes/service037/faults.py` (the GitLabStand create
operation against a local TLS receiver, six cut points) and `probes/deadline/proof.py`
(watch and resume contend for one open timer). A record keeps the reference counters of
every case, the digest of the CLI and of the probes, the ordered cut points and the
command of the replay. The reference itself is `alula.alula_cli.faults` (fault_cases).

Exit codes: 0 success; 1 a defect (a case differs from its record, a record the checker
refuses, a mutant the checker accepts); 2 the environment (no CLI, changed probes, a
broken record). A replay that differs saves its first failure beside the record.
"""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import shlex
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "probes" / "service037"
PROBES = ("probes/service037/faults.py", "probes/service037/crash.py", "probes/service037/gitlab.alula.md",
          "probes/service037/registry.md", "probes/deadline/proof.py", "probes/deadline/deadline.alula.md",
          "probes/deadline/registry.md", "src/service_adapters/gitlab.nv", "tools/fault_matrix.py")
FORMAT = "alula-faults"
VERSION = 1
DEADLINE_TIMEOUT = 600
# The ordered cut points of every case; the record keeps them as the scenario of the replay.
CUTS = {
    "before-send": ["prepare", "withdraw the grant (the binding changes)", "resume", "resume"],
    "before-commit": ["prepare", "resume", "the receiver accepts, holds the reply", "SIGKILL", "resume", "two resumes together", "resume"],
    "after-commit": ["prepare", "resume", "the receiver commits, holds the reply", "SIGKILL", "resume", "two resumes together", "resume"],
    "lost-reply": ["prepare", "resume (the reply never comes)", "resume", "two resumes together", "resume"],
    "success": ["prepare", "resume", "two resumes together", "resume"],
    "rollback-control": ["prepare", "image of the sender", "resume (the reply never comes)", "the image is put back", "resume", "two resumes together", "resume"],
}
COMPARABLE = ("name", "outcome", "admissions", "intends", "admits", "posts", "lookups", "effects", "checks", "passes")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    return sha((ROOT / path).read_bytes())


def git(*words):
    done = subprocess.run(["git", *words], cwd=ROOT, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def journal_counts(root):
    """The lines of every journal image under `root`: what the sender admits on its own."""
    intends = admits = 0
    for journal in sorted(root.rglob("inst.journal")):
        lines = journal.read_text().splitlines()
        intends += lines.count("intend gitlab-1")
        admits += lines.count("admit gitlab-1")
    return intends, admits


def service_case(cli, case):
    # The probe is imported, not run: its cut points, its receiver and its assertions are the case.
    sys.path.insert(0, str(SERVICE))
    try:
        import faults  # noqa: E402  (probes/service037/faults.py)
    finally:
        sys.path.pop(0)
    with tempfile.TemporaryDirectory(prefix="alula-faults-") as work:
        root = Path(work)
        with faults.fixture(root, faults.CutReceiver) as (server, ca):
            admissions, status = faults.run(cli, root, server, ca, case)
            posts, lookups, effects = faults.counts(server)
        intends, admits = journal_counts(root)
    return dict(name=case, outcome=status, admissions=admissions, intends=intends, admits=admits,
                posts=posts, lookups=lookups, effects=effects, checks=0, passes=[])


def deadline_case(cli):
    done = subprocess.run([sys.executable, "-I", str(ROOT / "probes/deadline/proof.py"), str(cli)],
                          cwd=ROOT, capture_output=True, text=True, timeout=DEADLINE_TIMEOUT)
    passes = [line for line in done.stdout.splitlines() if line.startswith("PASS ")]
    if done.returncode != 0 or not passes:
        # The first failure stays with the record even after a later successful replay.
        tail = (done.stderr or done.stdout).strip().splitlines()[-1:] or ["no output"]
        return dict(name="deadline-race", outcome="crashed", admissions=0, intends=0, admits=0, posts=0,
                    lookups=0, effects=0, checks=0, passes=[], error=tail[0])
    return dict(name="deadline-race", outcome="passed", admissions=0, intends=0, admits=0, posts=0,
                lookups=0, effects=0, checks=len(passes), passes=passes)


def cut_of(name):
    if name in CUTS:
        return list(CUTS[name])
    return ["start (the timer is admitted, the term is on the disk)", "watch and resume contend",
            "the term passes; an old snapshot with a new tail", "an interrupted admission", "invalid journals"]


def run_matrix(cli, names=None):
    cases = []
    for case in (*CUTS, "deadline-race"):
        if names and case not in names:
            continue
        started = time.monotonic()
        row = service_case(cli, case) if case in CUTS else deadline_case(cli)
        row["spent_ms"] = int((time.monotonic() - started) * 1000)
        row["cut"] = cut_of(case)
        cases.append(row)
        print(json.dumps({k: row[k] for k in ("name", "outcome", "admissions", "posts", "effects")}), flush=True)
    return cases


def record(cli, out, code):
    if not cli.is_file():
        sys.exit(f"environment: no CLI {cli}")
    scenario = dict(
        kind=FORMAT, version=VERSION,
        recorded=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        seed=0, python=platform.python_version(), system=platform.system(),
        subject=dict(cli=str(cli), name=cli.name, cli_sha256=file_sha(cli), code=code or git("rev-parse", "HEAD"),
                     tree=("dirty" if git("status", "--porcelain") else "clean")),
        probes=[dict(path=p, sha256=file_sha(p)) for p in PROBES],
        replay=f"python3 -EsB tools/fault_matrix.py replay {os.path.relpath(out, ROOT)}",
        cases=run_matrix(cli),
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(scenario, indent=1, sort_keys=True) + "\n")
    print(f"recorded {len(scenario['cases'])} fault cases in {out}")


def environment_problem(scenario, cli_override):
    if scenario.get("kind") != FORMAT or scenario.get("version") != VERSION:
        return f"not a record of the faults matrix {VERSION}"
    cli = Path(cli_override or scenario["subject"]["cli"])
    if not cli.is_file():
        return f"no CLI {cli}"
    if not cli_override and sha(cli.read_bytes()) != scenario["subject"]["cli_sha256"]:
        return f"the CLI {cli} differs from the recorded digest {scenario['subject']['cli_sha256']}"
    for probe in scenario["probes"]:
        if file_sha(probe["path"]) != probe["sha256"]:
            return f"the probe {probe['path']} changed since the record"
    if not scenario.get("replay"):
        return "the record has no replay command"
    return ""


def replay(path, cli_override):
    scenario = json.loads(path.read_text())
    problem = environment_problem(scenario, cli_override)
    if problem:
        sys.exit(f"environment: {problem}")
    cli = Path(cli_override or scenario["subject"]["cli"])
    again = run_matrix(cli)
    old = {row["name"]: row for row in scenario["cases"]}
    differences = []
    for row in again:
        was = old.get(row["name"])
        if was is None:
            differences.append(f"{row['name']}: not in the record")
            continue
        for key in COMPARABLE:
            if row.get(key, []) != was.get(key, []):
                differences.append(f"{row['name']}: {key} is {row.get(key)!r}, the record says {was.get(key)!r}")
    for name in old.keys() - {row["name"] for row in again}:
        differences.append(f"{name}: the record has it, the replay does not")
    if differences:
        # The first failure is kept even after a later successful replay.
        first = path.with_name(path.stem + ".first-failure.json")
        if not first.exists():
            first.write_text(json.dumps(dict(replayed=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                                             differences=differences, cases=again), indent=1, sort_keys=True) + "\n")
        print("\n".join("DIFF " + line for line in differences))
        print(f"defect: the replay differs from {path} (kept in {first.name})")
        return 1
    print(f"replay ok: {len(again)} cases as recorded in {path.name}")
    return 0


MUTANTS = (
    ("duplicate-send", "a second send of the same request is written into the record"),
    ("duplicate-admission", "a second admission is written into the journal counters"),
    ("foreign-effect", "the receiver has an effect the sender never sent"),
    ("lost-outcome", "a lost reply is recorded as finished"),
    ("missing-case", "the case of the lost reply is dropped"),
    ("twice-case", "one case is recorded twice"),
    ("fewer-checks", "one check of the deadline probe is dropped"),
    ("no-replay", "the record cannot be repeated"),
)


def mutated(scenario, kind):
    """A deliberate fault in a good record; the checker must refuse each one."""
    import copy
    rows = copy.deepcopy(scenario["cases"])
    named = {row["name"]: row for row in rows}
    one = named["success"]
    if kind == "duplicate-send":
        one["posts"] += 1
    elif kind == "duplicate-admission":
        one["admissions"] += 1
        one["admits"] += 1
    elif kind == "foreign-effect":
        named["before-commit"]["effects"] += 1
    elif kind == "lost-outcome":
        named["after-commit"]["outcome"] = "finished"
    elif kind == "missing-case":
        rows = [row for row in rows if row["name"] != "lost-reply"]
    elif kind == "twice-case":
        rows.append(copy.deepcopy(one))
    elif kind == "fewer-checks":
        row = named["deadline-race"]
        row["passes"] = row["passes"][1:]
        row["checks"] = len(row["passes"])
    else:
        return dict(scenario, replay="")
    return dict(scenario, cases=rows)


def checker_run(checker, path):
    words = shlex.split(checker)
    if not words:
        sys.exit("environment: --checker is empty")
    done = subprocess.run([*words, str(path)], capture_output=True, text=True, timeout=120)
    return done.returncode, done.stdout + done.stderr


def mutate(path, checker, keep):
    scenario = json.loads(path.read_text())
    if checker:
        code, report = checker_run(checker, path)
        if code != 0:
            print(report, end="")
            sys.exit(f"defect: the checker refuses the record itself ({path})")
    survived = []
    work = Path(tempfile.mkdtemp(prefix="alula-faults-mutants-")) if keep else None
    with tempfile.TemporaryDirectory(prefix="alula-faults-mutants-") if work is None else contextlib.nullcontext(work) as folder:
        for kind, why in MUTANTS:
            mutant = Path(folder) / f"{kind}.json"
            mutant.write_text(json.dumps(mutated(scenario, kind), indent=1, sort_keys=True) + "\n")
            code, report = checker_run(checker, mutant)
            verdict = "detected" if code != 0 else "SURVIVED"
            print(f"{verdict} {kind}: {why} (exit {code})")
            if code == 0:
                survived.append(kind)
                print(report, end="")
    if survived:
        sys.exit(f"defect: the checker accepted {len(survived)} mutant(s): {', '.join(survived)}")
    if work:
        print(f"mutants kept in {work}")
    print(f"negative mutation ok: {len(MUTANTS)} of {len(MUTANTS)} mutants refused")
    return 0


def main():
    if not __debug__:
        sys.exit("assertions required")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    made = commands.add_parser("record")
    made.add_argument("--cli", type=Path, required=True)
    made.add_argument("--out", type=Path, required=True)
    made.add_argument("--code", default="", help="the code revision when it is not the checkout")
    again = commands.add_parser("replay")
    again.add_argument("scenario", type=Path)
    again.add_argument("--cli", type=Path, help="another CLI with the same behaviour")
    negative = commands.add_parser("mutate")
    negative.add_argument("scenario", type=Path)
    negative.add_argument("--checker", default=os.environ.get("ALULA_FAULTS_CHECKER", ""),
                          help="the command of the checker; the file of the mutant is appended")
    negative.add_argument("--keep", action="store_true", help="keep the mutant files and print their folder")
    args = parser.parse_args()
    if args.command == "record":
        record(args.cli.resolve(), args.out if args.out.is_absolute() else ROOT / args.out, args.code)
    elif args.command == "replay":
        sys.exit(replay(args.scenario, args.cli.resolve() if args.cli else ""))
    else:
        if not args.checker:
            parser.error("mutate needs --checker or ALULA_FAULTS_CHECKER")
        sys.exit(mutate(args.scenario, args.checker, args.keep))


if __name__ == "__main__":
    main()
