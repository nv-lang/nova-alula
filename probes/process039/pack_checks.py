"""Linux acceptance for `alula pack-checks PROFILE NEW_ABS_DIR`. No services."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index_control import prepare, inventory, substitute

GIT = "/usr/bin/git"
ARGV = {"head": ["diff", "--check", "HEAD"], "cached": ["diff", "--cached", "--check"]}
ORDER = ["head", "head", "cached"]
LIMIT = 180
MEMBERS = {"grant.json", "executor.toml", "input.json", "check_plan.alula.md", "registry.md"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(root, cli):
    repo, altered = prepare(root)
    original = inventory(repo)
    def request(name):
        return dict(program=GIT, folder=str(repo), argv=ARGV[name], stdin="")

    owner = dict(version=1, plan_id="verify", folder=str(repo),
                 grants={name: dict(program=GIT, argv=ARGV[name], stdin="") for name in ARGV},
                 checks=ORDER)
    profile = root / "owner.json"

    def write(data):
        profile.write_bytes(json.dumps(data).encode() if isinstance(data, dict) else data)

    def pack(source, dest, trace):
        result = subprocess.run(["strace", "-f", "-qq", "-s", "4096", "-e",
                                 "trace=execve,execveat", "-o", str(trace), cli, "pack-checks",
                                 str(source), str(dest)], cwd=root, capture_output=True, timeout=LIMIT)
        started = launches(trace)
        assert started and started[0][0] == str(cli), started
        return result, started[1:]

    def refused(result, started, dest):
        assert result.returncode != 0, (result.returncode, result.stdout, result.stderr)
        assert [c for _, _, c in started] == [], started
        if dest is not None:
            assert not dest.exists() and not dest.is_symlink(), dest

    def verify_pack(dest, order=ORDER):
        assert dest.is_dir() and not dest.is_symlink()
        assert not (dest / ".alula").exists()
        assert dest.stat().st_mode & 0o7777 == 0o700, oct(dest.stat().st_mode)
        assert {p.name for p in dest.iterdir()} == MEMBERS
        assert all(p.is_file() and p.stat().st_mode & 0o7777 == 0o600 and not p.is_symlink() for p in dest.iterdir())
        grants = json.loads((dest / "grant.json").read_bytes())
        assert isinstance(grants, dict) and grants.get("version") == 1
        assert set(grants["grants"]) == set(ARGV)
        for name, want in owner["grants"].items():
            got = grants["grants"][name]
            assert {k: got[k] for k in want} == want, name
            assert got["folder"] == str(repo), name
        assert grants["plan"] == {"field": "checks", "input_sha256": sha((dest / "input.json").read_bytes())}
        plan = json.loads((dest / "input.json").read_bytes())
        assert plan["plan_id"] == "verify"
        assert all(item["$record"] == "Check" for item in plan["checks"])
        assert [item["fields"]["grant"] for item in plan["checks"]] == order
        for item in plan["checks"]:
            fields = item["fields"]
            assert {k: fields[k] for k in ("program", "folder", "argv", "stdin")} == request(fields["grant"])
        config = tomllib.loads((dest / "executor.toml").read_text())
        assert config["timeout_ms"] == 30000
        assert config["stdout_limit"] == config["stderr_limit"] == 65536
        assert config["authority"] == str(dest)
        assert config["grant_sha256"] == sha((dest / "grant.json").read_bytes())
        machine = Path(__file__).resolve().parents[1] / "check_plan"
        for name in ("check_plan.alula.md", "registry.md"):
            assert (dest / name).read_bytes() == (machine / name).read_bytes(), name
        # The packed directory runs as a plan: two repeats, then a replay with no launch.
        words = ["prepare", "check_plan.alula.md", "--id", "packed", "--registry", "registry.md",
                 "--config", "executor.toml", "--input", "input.json"]
        prepared = run(dest, words, [])
        assert prepared.returncode == 0, prepared.stderr
        answer = run(dest, ["resume", "packed"], list(order))
        assert answer.returncode == 0 and answer.stdout.splitlines()[1] == b"finished Passed", answer.stderr
        fields = json.loads(answer.stdout.splitlines()[2])["fields"]
        assert fields["plan_id"] == "verify" and fields["total"] == len(fields["results"]) == len(order)
        for ordinal, item in enumerate(fields["results"], 1):
            row = item["fields"]
            assert row["ordinal"] == ordinal and row["grant"] == order[ordinal - 1]
            assert row["outcome"]["name"] == "Completed" and row["outcome"]["fields"]["code"] == 0
        assert run(dest, ["resume", "packed"], []).stdout == answer.stdout
        assert original == inventory(repo)
        return answer

    def launches(trace, *words):
        started = []
        lines = [line for line in trace.read_text().splitlines()
                 if re.search(r"\bexecve(at)?\(", line)]
        for line in lines:
            match = re.match(r'\d+\s+execve\("([^"]+)", (\[.*\]),.*?= (-?\d+)$', line)
            assert match, ("unparsed exec", line)
            started.append((match.group(1), json.loads(match.group(2)), int(match.group(3))))
        return started

    def run(cwd, words, expected):
        trace = root / "trace"
        result = subprocess.run(["strace", "-f", "-qq", "-s", "4096", "-e",
                                 "trace=execve,execveat", "-o", trace, cli, *words],
                                cwd=cwd, capture_output=True, timeout=LIMIT)
        launched = launches(trace)
        assert len(launched) == 1 + len(expected), (launched, result.stderr)
        assert launched[0][0] == str(cli) and launched[0][2] == 0
        for (program, argv, code), name in zip(launched[1:], expected):
            command = [GIT, *ARGV[name]] if isinstance(name, str) else name
            assert program == command[0] and argv == command and code == 0, (program, argv)
        return result

    write(owner)

    def twice(key, value, escaped):
        # Repeat a member after its first occurrence, once under its escaped spelling.
        first = b'"' + key.encode() + b'": ' + json.dumps(value).encode()
        assert whole.count(first) == 1, key
        return whole.replace(first, first + b', "' + (escaped or key).encode() + b'": '
                             + json.dumps(value).encode(), 1)

    # Success: a fresh private directory holding exactly the five members.
    good = root / "packed"
    result, started = pack(profile, good, root / "trace")
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert started == [], started
    members = {name: (good / name).read_bytes() for name in MEMBERS}
    verify_pack(good)

    # Malformed last item and malformed profile: nothing is created, Git never starts.
    whole = json.dumps(owner).encode()
    for bad in (whole[:-2] + b',{"grant":"head"}]}',       # object instead of a name
                whole[:-2] + b',"absent"]}',              # name without a grant
                whole[:-2] + b',"head",]',                # trailing comma
                whole[:-8],                               # cut last item
                whole + b"\ntrailing",
                json.dumps(dict(owner, checks=[])).encode(),
                # A one-item list is valid; it is tested below as a success.
                json.dumps(dict(owner, checks=["head", "HEAD"])).encode(),
                json.dumps(dict(owner, grants=dict(owner["grants"], head=dict(
                    program=GIT, argv=ARGV["cached"], stdin=42)))).encode(),
                json.dumps(dict(owner, version=2)).encode(),
                json.dumps(dict(owner, plan_id="invalid id")).encode(),
                json.dumps(dict(owner, grants={})).encode(),
                json.dumps(dict(owner, folder=str(repo / "a"))).encode(),
                # Duplicate keys, plain and escaped, must not be silently accepted.
                *(twice(key, value, alias) for key, value, alias in (
                    ("checks", ["head", "head", "cached"], None),
                    ("checks", ["head", "head", "cached"], "ch\\u0065cks"),
                    ("plan_id", "verify", "plan_\\u0069d"),
                    ("version", 1, None),
                    ("head", owner["grants"]["head"], "h\\u0065ad")))):
        write(bad)
        refused(*pack(profile, root / "malformed", root / "trace"), root / "malformed")
    assert not (root / "malformed").exists()

    # Missing source and a drifted index: the checkout changed after packing.
    gone = dict(owner, folder=str(root / "missing"))
    write(gone)
    refused(*pack(profile, root / "gone", root / "trace"), root / "gone")
    write(owner)
    # Pack with a clean index, then change only the index before resuming.
    pinned = root / "pinned"
    result, started = pack(profile, pinned, root / "trace")
    assert result.returncode == 0, (result.returncode, result.stderr)
    try:
        prepared = run(pinned, ["prepare", "check_plan.alula.md", "--id", "later", "--registry",
                                "registry.md", "--config", "executor.toml", "--input", "input.json"], [])
        assert prepared.returncode == 0, prepared.stderr
        substitute(repo, altered)
        late = run(pinned, ["resume", "later"], [])
        assert late.returncode in (1, 2), (late.returncode, late.stderr)
        assert (pinned / ".alula").is_dir()
    finally:
        shutil.rmtree(pinned / ".alula", ignore_errors=True)
        (repo / ".git/index").write_bytes(original[Path(".git/index")][1])
    assert original == inventory(repo)

    # Attempted overwrite of a real directory, of symlinks and of a file.
    stale = root / "stale"
    stale.mkdir()
    (stale / "keep").write_bytes(b"keep")
    refused(*pack(profile, stale, root / "trace"), None)
    assert {p.name for p in stale.iterdir()} == {"keep"} and (stale / "keep").read_bytes() == b"keep"
    link = root / "link"
    link.symlink_to(good)
    refused(*pack(profile, link, root / "trace"), None)
    assert link.is_symlink() and os.readlink(link) == str(good)
    assert {name: (good / name).read_bytes() for name in MEMBERS} == members
    dangling = root / "dangling"
    dangling.symlink_to(root / "nowhere")
    refused(*pack(profile, dangling, root / "trace"), None)
    assert dangling.is_symlink() and not os.path.exists(dangling)
    (root / "file").write_bytes(b"file")
    refused(*pack(profile, root / "file", root / "trace"), None)
    assert (root / "file").read_bytes() == b"file"

    # Concurrent publishers of one destination: exactly one wins.
    dest = root / "race"
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(pack, profile, dest, root / f"trace{n}") for n in range(2)]
        results = [future.result(timeout=LIMIT)[0] for future in futures]
    assert sorted(p.returncode for p in results) == [0, 1], [p.stderr for p in results]
    verify_pack(dest)
    assert {"repo", "owner.json", "packed", "stale", "link", "dangling", "file", "race", "pinned"
            } <= {q.name for q in root.iterdir()}
    assert original == inventory(repo)
    assert json.loads(profile.read_bytes()) == owner
    # A single check is a valid list.
    single = root / "single"
    (root / "single.json").write_bytes(json.dumps(dict(owner, checks=["cached"])).encode())
    result, started = pack(root / "single.json", single, root / "trace")
    assert result.returncode == 0 and started == [], (result.returncode, result.stderr)
    verify_pack(single, ["cached"])
    # Version 2 changes the capture budget, not the machine's answer bound.
    limits = dict(timeout_ms=1800000, stdout_limit=1048576, stderr_limit=0)
    long_plan = dict(owner, version=2, limits=limits)
    for bad in (dict(owner, limits=limits), dict(long_plan, limits={}),
                *(dict(long_plan, limits=dict(limits, stdout_limit=n))
                  for n in (1.5, True, "22", -1, 1048577))):
        write(bad)
        refused(*pack(profile, root / "bad-limit", root / "trace"), root / "bad-limit")
    for length, cap in ((65536, 65536), (65537, 65536), (65537, 1048576), (1048577, 1048576)):
        command = ["/usr/bin/head", "-c", str(length), "/dev/zero"]
        grant = dict(program=command[0], argv=command[1:], stdin="")
        cut = length > 65536
        checks = ["stream", "stream"] if cut else ["stream"]
        budget = dict(limits, stdout_limit=cap)
        write(dict(long_plan, grants={"stream": grant}, checks=checks, limits=budget))
        target = root / f"stream-{length}-{cap}"
        result, started = pack(profile, target, root / "trace")
        assert result.returncode == 0 and not started, result.stderr
        config = tomllib.loads((target / "executor.toml").read_text())
        assert all(config[k] == v for k, v in budget.items())
        prepared = run(target, ["prepare", "check_plan.alula.md", "--id", "capture",
                                "--registry", "registry.md", "--config", "executor.toml",
                                "--input", "input.json"], [])
        assert prepared.returncode == 0, prepared.stderr
        answer = run(target, ["resume", "capture"], [command])
        assert answer.returncode == 0, answer.stderr
        lines = answer.stdout.splitlines()
        assert lines[1] == (b"finished Failed" if cut else b"finished Passed")
        rows = json.loads(lines[2])["fields"]["results"]
        assert len(rows) == 1
        fields = rows[0]["fields"]["outcome"]["fields"]
        assert fields == dict(code=0, stdout_hex="00" * 65536, stdout_total=length,
                              stdout_truncated=cut, stderr_hex="", stderr_total=0,
                              stderr_truncated=False)
        instance = target / ".alula" / "capture"
        journal = (instance / "inst.journal").read_text()
        assert "process-2" not in journal
        done = [line for line in journal.splitlines() if line.startswith("done process-1 exit1 ")]
        assert len(done) == 1, journal
        cell = done[0].split()[-1].split(":")
        assert len(cell) == 7 and cell[0] == "0"
        for i, role, total, stored in ((1, "stdout", length, min(cap, length)), (4, "stderr", 0, 0)):
            path = instance / f"inst.process-1.{role}.v1"
            assert not path.is_symlink() and path.read_bytes() == bytes(stored)
            assert cell[i:i+3] == [str(stored), str(total), sha(bytes(stored))]
        replay = run(target, ["resume", "capture"], [])
        assert replay.returncode == 0 and replay.stdout == answer.stdout
        assert original == inventory(repo)
    print("PASS v2 limits, bounded answers, stored bytes, counts, digests and replay")
    print("PASS pack-checks: five private members, packing launches nothing, head repeated, "
          "cached, single check, replay 0, index drift after packing, malformed tail, duplicate "
          "keys, overwrite/symlink refused, one of two publishers, missing source")


def bounded(cli, root):
    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        pool.submit(check, root, cli).result(timeout=LIMIT)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        bounded(Path(sys.argv[1]).resolve(strict=True), Path(tmp))
