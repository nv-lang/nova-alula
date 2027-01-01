"""Linux acceptance for `alula pack-checks PROFILE NEW_ABS_DIR` followed by
prepare and resume on a real isolated Git repository. No services, no custom
worker: the only launched program besides the CLI is /usr/bin/git."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

GIT = "/usr/bin/git"
ARGV = {"head": ["diff", "--check", "HEAD"], "cached": ["diff", "--cached", "--check"]}
LIMIT = 180
MEMBERS = {"grant.json", "executor.toml", "input.json", "check_plan.alula.md", "registry.md"}
ENV = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
       "LC_ALL": "C"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args, expected=0):
    p = subprocess.run([GIT, *args], cwd=repo, capture_output=True, env=ENV, timeout=30)
    assert p.returncode == expected, (args, p.returncode, p.stderr)
    return p.stdout


def inventory(repo):
    return {p.relative_to(repo): (p.stat().st_mode, p.read_bytes())
            for p in repo.rglob("*") if p.is_file()}


def build(root):
    """A regular `.git` directory whose HEAD check is clean and whose cached
    check fails with exit 2: the staged blob carries trailing whitespace and
    the working file matches HEAD."""
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "a").write_bytes(b"clean\n")
    git(repo, "add", "a")
    git(repo, "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
        "commit", "-qm", "base")
    (repo / "a").write_bytes(b"clean\nadded  \n")
    git(repo, "add", "a")
    (repo / "a").write_bytes(b"clean\n")
    # The control copy answers the two grants directly; the sealed original is
    # only read from here on.
    control = root / "control"
    shutil.copytree(repo, control, symlinks=True)
    assert git(control, "diff", "--check", "HEAD") == b""
    assert b"trailing whitespace" in git(control, "diff", "--cached", "--check", expected=2)
    return repo


def check(root, cli):
    repo = build(root)
    expected_output = git(root / "control", *ARGV["cached"], expected=2)
    original = inventory(repo)

    def request(name):
        return dict(program=GIT, folder=str(repo), argv=ARGV[name], stdin="")

    def profile(name, order):
        target = root / f"{name}.json"
        target.write_bytes(json.dumps(dict(
            version=1, folder=str(repo), plan_id=name,
            grants={key: dict(program=GIT, argv=ARGV[key], stdin="") for key in ARGV},
            checks=order)).encode())
        return target

    def launches(trace):
        started = []
        for line in trace.read_text().splitlines():
            if not re.search(r"\bexecve(at)?\(", line):
                continue
            match = re.match(r'\d+\s+execve\("([^"]+)", (\[.*\]),.*?= (-?\d+)$', line)
            assert match, ("unparsed exec", line)
            started.append((match.group(1), json.loads(match.group(2)), int(match.group(3))))
        return started

    def run(cwd, words, expected, trace):
        p = subprocess.run(["strace", "-f", "-qq", "-s", "4096", "-e", "trace=execve,execveat",
                            "-o", str(trace), cli, *words], cwd=cwd, capture_output=True,
                           timeout=LIMIT)
        started = launches(trace)
        assert len(started) == 1 + len(expected), ("exec count", len(started), 1 + len(expected),
                                                  p.returncode, p.stdout, p.stderr)
        assert started[0][0] == str(cli) and started[0][2] == 0, started[0]
        for (program, argv, code), name in zip(started[1:], expected):
            command = [GIT, *ARGV[name]]
            assert (program, argv, code) == (command[0], command, 0), (program, argv, code)
        return p

    def pack(source, dest, order, ident):
        trace = root / f"trace-pack-{ident}"
        p = run(root, ["pack-checks", str(source), str(dest)], [], trace)
        assert p.returncode == 0, (p.returncode, p.stderr)
        assert dest.is_dir() and not dest.is_symlink() and not (dest / ".alula").exists()
        assert dest.stat().st_mode & 0o7777 == 0o700, oct(dest.stat().st_mode)
        assert {q.name for q in dest.iterdir()} == MEMBERS
        assert all(q.is_file() and not q.is_symlink() and q.stat().st_mode & 0o7777 == 0o600
                   for q in dest.iterdir())
        grants = json.loads((dest / "grant.json").read_bytes())
        assert isinstance(grants, dict) and grants["version"] == 1
        assert set(grants["grants"]) == set(ARGV)
        for name in ARGV:
            entry = grants["grants"][name]
            assert {k: entry[k] for k in ("program", "argv", "stdin", "folder")} == request(name), name
        assert grants["plan"] == {"field": "checks",
                                  "input_sha256": sha((dest / "input.json").read_bytes())}
        plan = json.loads((dest / "input.json").read_bytes())
        assert plan["plan_id"] == ident
        assert [item["fields"]["grant"] for item in plan["checks"]] == order
        for item in plan["checks"]:
            fields = item["fields"]
            assert item["$record"] == "Check"
            assert {k: fields[k] for k in ("program", "folder", "argv", "stdin")} == request(fields["grant"])
        config = tomllib.loads((dest / "executor.toml").read_text())
        assert config["authority"] == str(dest)
        assert config["grant_sha256"] == sha((dest / "grant.json").read_bytes())
        assert (config["timeout_ms"], config["stdout_limit"], config["stderr_limit"]) == (30000, 65536, 65536)
        machine = Path(__file__).resolve().parents[1] / "check_plan"
        for name in ("check_plan.alula.md", "registry.md"):
            assert (dest / name).read_bytes() == (machine / name).read_bytes(), name
        return {name: (dest / name).read_bytes() for name in MEMBERS}

    def prepare(dest, ident):
        p = run(dest, ["prepare", "check_plan.alula.md", "--id", "plan", "--registry", "registry.md",
                       "--config", "executor.toml", "--input", "input.json"], [], root / f"trace-prepare-{ident}")
        assert p.returncode == 0, (p.returncode, p.stderr)
        journal = dest / ".alula" / "plan" / "inst.journal"
        assert not journal.exists() or b"admit process-" not in journal.read_bytes()
        return dest / ".alula" / "plan"

    def answer(p, ident, end, order, total, codes):
        """The expected receipt: sent grants `order`, plan length `total`, exit
        codes `codes`, compared field by field with the actual stdout."""
        lines = p.stdout.splitlines()
        assert len(lines) >= 3, (lines, p.stderr)
        assert lines[1] == f"finished {end}".encode(), (lines[1:], p.stderr)
        fields = json.loads(lines[2])["fields"]
        assert (fields["plan_id"], fields["total"], fields["reason"]) == (ident, total, ""), fields
        assert len(fields["results"]) == len(order), fields
        assert [row["fields"]["grant"] for row in fields["results"]] == order
        assert [row["fields"]["ordinal"] for row in fields["results"]] == list(range(1, len(order) + 1)), fields
        for row, code in zip(fields["results"], codes):
            outcome = row["fields"]["outcome"]
            assert outcome["name"] == "Completed", outcome
            got = outcome["fields"]
            output = expected_output if code else b""
            assert got == dict(code=code, stdout_hex=output.hex(), stdout_total=len(output),
                               stderr_hex="", stderr_total=0, stdout_truncated=False,
                               stderr_truncated=False), got
        assert p.returncode == 0, (p.returncode, p.stderr)
        return fields

    # A fixed environment is part of the authority, never caller input.
    fixed = profile("fixed", ["head"])
    owner = json.loads(fixed.read_bytes())
    grant = owner["grants"]["head"]
    for i, policy in enumerate([{"set": {"PATH": "/bin"}}, {"inherit": ["PATH"]},
                                {"optional": ["HOME"]}, {"set": {"X": "", "x": ""}},
                                {"set": {"X": "a\0b"}}]):
        if i == 1:
            owner.update(version=2, limits=dict(timeout_ms=30000, stdout_limit=65536, stderr_limit=65536))
        grant["env"] = policy
        fixed.write_text(json.dumps(owner))
        refused = root / f"invalid-{i}"
        p = run(root, ["pack-checks", str(fixed), str(refused)], [], root / f"trace-env-{i}")
        assert p.returncode == 1 and not refused.exists(), (i, p.stderr)
    grant["env"] = {"set": {"PATH": "/usr/bin:/bin"}}
    fixed.write_text(json.dumps(owner))
    dest = root / "fixed-package"
    pack(fixed, dest, ["head"], "fixed")
    instance = prepare(dest, "fixed")
    manifest = dest / "grant.json"
    saved = manifest.read_bytes()
    assert json.loads(saved)["grants"]["head"]["env"] == grant["env"]
    manifest.write_bytes(saved.replace(b"/usr/bin:/bin", b"/bin"))
    p = run(dest, ["resume", "plan"], [], root / "trace-env-changed")
    assert p.returncode != 0 and manifest.read_bytes() != saved
    journal = instance / "inst.journal"
    assert not journal.exists() or b"admit " not in journal.read_bytes()
    manifest.write_bytes(saved)
    first = run(dest, ["resume", "plan"], ["head"], root / "trace-env-first")
    answer(first, "fixed", "Passed", ["head"], 1, [0])
    recorded = journal.read_bytes()
    replay = run(dest, ["resume", "plan"], [], root / "trace-env-repeat")
    assert replay.returncode == 0 and replay.stdout == first.stdout and recorded == journal.read_bytes()
    print("PASS fixed env, invalid profiles, drift before admission, restore and replay")

    # Passed plan on the repository as packed: HEAD three times.
    passing = root / "passing"
    order = ["head", "head", "head"]
    members = pack(profile("passing", order), passing, order, "passing")
    assert original == inventory(repo)
    instance = prepare(passing, "passing")
    p = run(passing, ["resume", "plan"], order, root / "trace-resume-passing")
    fields = answer(p, "passing", "Passed", order, 3, [0, 0, 0])
    journal = (instance / "inst.journal").read_bytes()
    admits = journal.count(b"admit process-")
    assert admits == 3, journal
    replay = run(passing, ["resume", "plan"], [], root / "trace-replay-passing")
    assert (replay.returncode, replay.stdout) == (p.returncode, p.stdout), replay.stderr
    assert (instance / "inst.journal").read_bytes() == journal
    assert original == inventory(repo)
    assert {name: (passing / name).read_bytes() for name in MEMBERS} == members

    # Failed plan: the cached check exits 2 and the tail is never sent.
    # The index is already staged with whitespace, so the pack pins the failing state.
    failing = root / "failing"
    order = ["head", "cached", "head", "cached"]
    pack(profile("failing", order), failing, order, "failing")
    assert original == inventory(repo)
    instance = prepare(failing, "failing")
    p = run(failing, ["resume", "plan"], ["head", "cached"], root / "trace-resume-failing")
    answer(p, "failing", "Failed", order[:2], 4, [0, 2])
    journal = (instance / "inst.journal").read_bytes()
    assert journal.count(b"admit process-") == 2 and b"process-3" not in journal, journal
    # Exactly two admitted attempts left artifacts; the unsent tail left none.
    for pattern in ("inst.process-*.body", "inst.process-*.stdout.v1", "inst.process-*.stderr.v1"):
        assert sorted(q.name for q in instance.glob(pattern)) == [
            pattern.replace("*", str(n)) for n in (1, 2)], pattern
    replay = run(failing, ["resume", "plan"], [], root / "trace-replay-failing")
    assert (replay.returncode, replay.stdout) == (p.returncode, p.stdout), replay.stderr
    assert (instance / "inst.journal").read_bytes() == journal
    assert original == inventory(repo)

    # Failure at the first position: one exec, no admission beyond it.
    first = root / "first"
    order = ["cached", "head"]
    pack(profile("first", order), first, order, "first")
    instance = prepare(first, "first")
    p = run(first, ["resume", "plan"], ["cached"], root / "trace-resume-first")
    answer(p, "first", "Failed", ["cached"], 2, [2])
    journal = (instance / "inst.journal").read_bytes()
    assert journal.count(b"admit process-") == 1 and b"process-2" not in journal, journal
    assert run(first, ["resume", "plan"], [], root / "trace-replay-first").stdout == p.stdout
    assert (instance / "inst.journal").read_bytes() == journal
    assert original == inventory(repo)
    # Reverse the fault. Only the working tree now carries the bad line.
    git(repo, "reset", "-q", "HEAD", "--", "a")
    (repo / "a").write_bytes(b"clean\nadded  \n")
    opposite = root / "opposite"
    shutil.copytree(repo, opposite)
    assert git(opposite, *ARGV["cached"]) == b""
    assert git(opposite, *ARGV["head"], expected=2) == expected_output
    original = inventory(repo)
    for ident, order, end, codes in [
        ("index", ["cached"], "Passed", [0]),
        ("work", ["cached", "head", "cached"], "Failed", [0, 2]),
    ]:
        dest = root / ident
        pack(profile(ident, order), dest, order, ident)
        instance = prepare(dest, ident)
        sent = order[:len(codes)]
        p = run(dest, ["resume", "plan"], sent, root / f"trace-resume-{ident}")
        answer(p, ident, end, sent, len(order), codes)
        journal = (instance / "inst.journal").read_bytes()
        assert journal.count(b"admit process-") == len(sent)
        replay = run(dest, ["resume", "plan"], [], root / f"trace-replay-{ident}")
        assert (replay.returncode, replay.stdout) == (p.returncode, p.stdout)
        assert (instance / "inst.journal").read_bytes() == journal
        assert original == inventory(repo)
    print("PASS cached clean and HEAD dirty, HEAD passed 0/3/0, cached exit 2 stops tail 0/2/0, "
          "first-check failure 0/1/0, admissions unchanged on replay, checkout untouched")


def bounded(cli):
    # A thread bounds the whole run; the temporary tree is removed afterwards.
    with tempfile.TemporaryDirectory() as tmp:
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            pool.submit(check, Path(tmp), cli).result(timeout=900)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].startswith("/"):
        sys.exit("usage: process.py /absolute/path/to/alula")
    bounded(Path(sys.argv[1]).resolve(strict=True))
