"""Scenario 4, Linux acceptance: one long real check through the ordinary
executor. `alula pack-checks` (version 2) pins the exact `nova-heavy-slot
--targeted NOVA test ...` grant with a fixed environment, prepare starts
nothing, the first resume launches it once, the second resume launches
nothing. Use a disposable projection. The runner writes build caches.
The private directory printed at startup retains traces and receipts."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib

GIT = "/usr/bin/git"
TEST = ["test", "novac/src/pipeline", "--filter", "assoc_import_test", "--jobs", "1",
        "--timeout", "1200"]
LIMITS = dict(timeout_ms=3600000, stdout_limit=65536, stderr_limit=65536)
ENV_SET = {"PATH": "/usr/bin:/bin"}
SLOT_SHA = "d8ecb2c7c7eaf177eec40aa4008eb08488946c0d688790b2be3bef4fc804fb12"
NOVA_SHA = "c7f0ed5af3ffc7ddba9b2a6ac56cba7ccc669796f9a1a66307ee70ace9ddbe77"
MEMBERS = {"grant.json", "executor.toml", "input.json", "check_plan.alula.md", "registry.md"}
GRANT = "nova_test"
IDENT = "targeted"
GIT_ENV = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
           "LC_ALL": "C"}
# The external deadline covers the slot wait and the test's own 1200 s; the
# probe waits beyond it so the executor, not the probe, reports an overrun.
WALL = LIMITS["timeout_ms"] // 1000 + 600


def sha(data):
    return sha256(data).hexdigest()


def git(repo, *args):
    p = subprocess.run([GIT, *args], cwd=repo, capture_output=True, env=GIT_ENV, timeout=120)
    assert p.returncode == 0, (args, p.returncode, p.stderr)
    return p.stdout


def tree_state(repo):
    return (git(repo, "rev-parse", "HEAD"), git(repo, "status", "--porcelain", "--untracked-files=all"),
            (repo / ".git/index").read_bytes())


def launches(trace):
    started = []
    pending = {}
    for line in trace.read_text().splitlines():
        resumed = re.fullmatch(r"(\d+)\s+<\.\.\. execve resumed>(.*)", line)
        if resumed:
            line = pending.pop(resumed[1]) + resumed[2]
        if not re.search(r"\bexecve(at)?\(", line):
            continue
        if line.endswith(" <unfinished ...>"):
            pid = line.split()[0]
            assert pid not in pending and "execve(" in line, line
            pending[pid] = line.removesuffix(" <unfinished ...>")
            continue
        match = re.match(r'\d+\s+execve\("([^"]+)", (\[.*\]),.*?= (-?\d+)$', line)
        assert match, ("unparsed exec", line)
        started.append((match.group(1), match.group(2), int(match.group(3)), line))
    assert not pending, list(pending)
    return started


def check(root, cli, repo, slot, nova, home):
    assert sha(Path(slot).read_bytes()) == SLOT_SHA
    assert sha(Path(nova).read_bytes()) == NOVA_SHA
    words = [slot, "--targeted", nova, *TEST]
    assert (repo / "novac/src/pipeline").is_dir(), "checkout has no novac/src/pipeline"
    assert any("assoc_import_test" in p.name for p in (repo / "novac/src/pipeline").iterdir()), \
        "no unit named assoc_import_test in the checkout"
    before = tree_state(repo)
    assert before[1] == b"", ("checkout is not clean", before[1])
    assert home.is_dir(), home

    profile = root / "owner.json"
    owner = dict(version=2, plan_id=IDENT, folder=str(repo),
                 grants={GRANT: dict(program=slot, argv=words[1:], stdin="",
                                      env={"set": dict(ENV_SET, NOVA_HOME=str(home))})},
                 checks=[GRANT], limits=LIMITS)
    profile.write_bytes(json.dumps(owner).encode())

    def run(cwd, args, trace):
        p = subprocess.run(["strace", "-f", "-qq", "-s", "4096", "-e", "signal=none", "-e", "trace=execve,execveat",
                            "-o", str(trace), cli, *args], cwd=cwd, capture_output=True,
                           env=GIT_ENV, timeout=WALL)
        trace.with_suffix(".out").write_bytes(p.stdout)
        trace.with_suffix(".err").write_bytes(p.stderr)
        started = launches(trace)
        assert started and started[0][0] == str(cli) and started[0][2] == 0, started[:1]
        return p, started[1:]

    def granted(started):
        """The exact granted command, launched once; returns its exit code."""
        hits = [(program, argv, code) for program, argv, code, _ in started if program == slot and json.loads(argv) == words]
        assert [program for program, _, _ in hits] == [slot], started
        assert sum(entry[0] == slot for entry in started) == 1
        assert "/* 2 vars */" in next(entry[3] for entry in started if entry[0] == slot)
        return hits[0][2]

    # Packing reads the profile and pins the checkout; it launches nothing.
    dest = root / "packed"
    p, started = run(root, ["pack-checks", str(profile), str(dest)], root / "trace-pack")
    assert p.returncode == 0, (p.returncode, p.stderr)
    assert started == [], started
    assert dest.is_dir() and not dest.is_symlink() and not (dest / ".alula").exists()
    assert dest.stat().st_mode & 0o7777 == 0o700
    assert {q.name for q in dest.iterdir()} == MEMBERS
    assert all(q.is_file() and not q.is_symlink() and q.stat().st_mode & 0o7777 == 0o600
               for q in dest.iterdir())
    grants = json.loads((dest / "grant.json").read_bytes())
    assert isinstance(grants, dict) and grants["version"] == 1
    assert set(grants["grants"]) == {GRANT}
    want = owner["grants"][GRANT]
    got = grants["grants"][GRANT]
    assert {k: got[k] for k in ("program", "argv", "stdin", "env")} == want, got
    assert got["folder"] == str(repo)
    assert grants["plan"] == {"field": "checks",
                              "input_sha256": sha((dest / "input.json").read_bytes())}
    plan = json.loads((dest / "input.json").read_bytes())
    assert plan["plan_id"] == IDENT
    assert [item["fields"]["grant"] for item in plan["checks"]] == [GRANT]
    fields = plan["checks"][0]["fields"]
    assert plan["checks"][0]["$record"] == "Check"
    assert (fields["program"], fields["argv"], fields["folder"], fields["stdin"]) == (
        slot, words[1:], str(repo), "")
    config = tomllib.loads((dest / "executor.toml").read_text())
    assert all(config[k] == v for k, v in LIMITS.items()), config
    assert config["authority"] == str(dest)
    assert config["grant_sha256"] == sha((dest / "grant.json").read_bytes())
    machine = Path(__file__).resolve().parents[1] / "check_plan"
    for name in ("check_plan.alula.md", "registry.md"):
        assert (dest / name).read_bytes() == (machine / name).read_bytes(), name
    members = {name: (dest / name).read_bytes() for name in MEMBERS}
    print("PASS pack-checks v2: pinned grant with env, 3600000 ms, no launch", flush=True)

    # Prepare records the plan and admits nothing.
    p, started = run(dest, ["prepare", "check_plan.alula.md", "--id", "plan", "--registry",
                            "registry.md", "--config", "executor.toml", "--input", "input.json"],
                     root / "trace-prepare")
    assert p.returncode == 0, (p.returncode, p.stderr)
    assert started == [], started
    instance = dest / ".alula" / "plan"
    journal = instance / "inst.journal"
    assert not journal.exists() or b"admit process-" not in journal.read_bytes()

    manifest = dest / "grant.json"
    saved = manifest.read_bytes()
    altered = saved.replace(b"/usr/bin:/bin", b"/bin")
    assert altered != saved
    manifest.write_bytes(altered)
    refused, started = run(dest, ["resume", "plan"], root / "trace-refusal")
    assert refused.returncode != 0 and not started
    assert not journal.exists() or b"admit " not in journal.read_bytes()
    manifest.write_bytes(saved)
    print("PASS changed environment refused before admission", flush=True)

    # First resume: the slot and Nova each start exactly once with the exact
    # argv, Nova inherits only the granted environment, the test passes.
    p, started = run(dest, ["resume", "plan"], root / "trace-resume")
    assert granted(started) == 0, started
    novas = [(program, argv, code, line) for program, argv, code, line in started if program == str(nova)]
    assert len(novas) == 1, [line for _, _, _, line in started]
    assert json.loads(novas[0][1]) == [str(nova), *TEST] and novas[0][2] == 0, novas[0][:3]
    count = re.search(r"/\* (\d+) vars \*/", novas[0][3])
    assert count and int(count.group(1)) == 6, novas[0][3]
    assert p.returncode == 0, (p.returncode, p.stderr)
    lines = p.stdout.splitlines()
    assert len(lines) == 3 and lines[1] == b"finished Passed", (lines, p.stderr)
    report = json.loads(lines[2])["fields"]
    assert (report["plan_id"], report["total"], report["reason"]) == (IDENT, 1, ""), report
    assert len(report["results"]) == 1
    row = report["results"][0]["fields"]
    assert (row["ordinal"], row["grant"]) == (1, GRANT)
    assert row["outcome"]["name"] == "Completed"
    outcome = row["outcome"]["fields"]
    assert (outcome["code"], outcome["stdout_truncated"], outcome["stderr_truncated"]) == (0, False, False), outcome
    out = bytes.fromhex(outcome["stdout_hex"])
    err = bytes.fromhex(outcome["stderr_hex"])
    assert len(out) == outcome["stdout_total"] and len(err) == outcome["stderr_total"], outcome
    # The streams are the real answer of the runner and the slot, not a stub.
    assert out.splitlines()[-2:] == [b"===== SUMMARY =====", b"PASS: 1  FAIL: 0"], out
    assert b"assoc_import_test" in out + err, (out, err)
    assert b"Acquired Nova slot (targeted)" in err, err
    # Journal and stored streams agree with the answer: one admission, one effect.
    first = journal.read_bytes()
    assert first.count(b"admit process-") == 1 and b"process-2" not in first, first
    done = [line for line in first.decode().splitlines() if line.startswith("done process-1 ")]
    assert len(done) == 1, first
    cell = done[0].split()[-1].split(":")
    assert len(cell) == 7 and cell[0] == "0", done
    for i, role, data in ((1, "stdout", out), (4, "stderr", err)):
        path = instance / f"inst.process-1.{role}.v1"
        assert not path.is_symlink() and path.read_bytes() == data, role
        assert cell[i:i + 3] == [str(len(data)), str(len(data)), sha(data)], (role, done)
    stored = {q.name: q.read_bytes() for q in instance.iterdir() if q.is_file() and q.name.startswith("inst.process-")}
    assert "inst.process-1.body" in stored
    print(f"PASS first resume: one slot, one Nova, {len(out)} stdout bytes, "
          "one compilation unit passed, one admission", flush=True)

    # Second resume: the same answer from the journal, nothing starts.
    replay, started = run(dest, ["resume", "plan"], root / "trace-replay")
    assert started == [], started
    assert (replay.returncode, replay.stdout) == (0, p.stdout), replay.stderr
    assert journal.read_bytes() == first
    assert {q.name: q.read_bytes() for q in instance.iterdir() if q.is_file() and q.name.startswith("inst.process-")} == stored
    assert sha(Path(slot).read_bytes()) == SLOT_SHA and sha(Path(nova).read_bytes()) == NOVA_SHA
    assert tree_state(repo) == before, "checkout changed"
    assert {name: (dest / name).read_bytes() for name in MEMBERS} == members
    assert json.loads(profile.read_bytes()) == owner
    print("PASS second resume: 0 launches, identical answer, journal and streams unchanged, "
          "checkout untouched")


def absolute(arg):
    assert arg.startswith("/"), arg
    return Path(arg).resolve(strict=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 6:
        sys.exit("python3 -IB targeted.py /abs/alula /abs/clean/checkout "
                 "/abs/nova-heavy-slot /abs/nova /abs/NOVA_HOME")
    cli, repo, slot, nova = (absolute(arg) for arg in sys.argv[1:5])
    home_arg = sys.argv[5]
    assert home_arg.startswith("/") and home_arg == os.path.normpath(home_arg), home_arg
    home = Path(home_arg)
    root = Path(tempfile.mkdtemp(prefix="pilot4-"))
    print("Private evidence:", root, flush=True)
    check(root, cli, repo, str(slot), str(nova), home)
