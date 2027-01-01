"""Read a synthetic thread log and observe a real private fast-forward."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def digest(b):
    return sha256(b).hexdigest()


def proof(cli, root, owner="owner", reviewer="other", extra=None):
    fixture = Path(__file__).parent
    for name in ("child.alula.md", "merge.alula.md", "registry.md", "bb_double.py"):
        shutil.copyfile(fixture / name, root / name)
    reader = root / "bb_double.py"
    reader.chmod(0o700)
    repo = root / "release"
    repo.mkdir()
    git = Path("/usr/bin/git")
    env = dict(PATH="/usr/bin:/bin", HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL="/dev/null", BB_CLI=str(reader))

    def cmd(*args, rc=0):
        proc = subprocess.run(args, cwd=root, env=env, capture_output=True, timeout=60)
        assert proc.returncode == rc, (args, proc.returncode, proc.stdout, proc.stderr)
        return proc.stdout

    def g(*args):
        return cmd(git, "-C", repo, *args).strip().decode()

    def commit(name):
        (repo / "data").write_text(name)
        g("add", "data")
        g("-c", "user.name=Fixture", "-c", "user.email=tests@example.invalid",
          "commit", "-qm", name)
        return g("rev-parse", "HEAD")

    g("init", "-q", "--initial-branch=release")
    if extra:
        (repo / "deleted").write_text("obsolete")
        g("add", "deleted")
    base = commit("base")
    g("switch", "-qc", "candidate")
    if extra:
        g("rm", "deleted")
        (repo / "same").write_bytes(b"\x00same")
        (repo / "added").write_text("owner")
        g("add", "same", "added")
    sha = commit("candidate")
    g("switch", "-q", "release")
    d = root / ".alula" / "demo"
    snap = d / "inst.snapshot"
    report = root / "report"
    report.write_bytes(b"passed")
    reports = [report]
    if extra:
        reports.append(extra(repo, base, sha))
    evidence = digest("".join(digest(path.read_bytes()) for path in reports).encode())
    policy = dict(version=1, state="Review", signal="decide", owner=owner,
                  reviewer=reviewer, after=7, instance=str(d), candidate="candidate",
                  evidence="evidence", reported="", reports=list(map(str, reports)),
                  required={"output": 2}, output={"approved": "decision"},
                  source=dict(project="project", host="host", server="server",
                              sha256=digest(reader.read_bytes())),
                  merge=dict(state="Merge", signal="merged", root=str(repo),
                             branch="release", base="base", git_sha256=digest(git.read_bytes())))

    def write(name, obj):
        (root / name).write_text(json.dumps(obj))

    def state():
        return json.loads(json.loads(snap.read_bytes())["data"])

    def refused(*args):
        before = {f.name: f.read_bytes() for f in d.iterdir() if f.is_file()}
        cmd(cli, "resume", "demo", *args, rc=1)
        assert before == {f.name: f.read_bytes() for f in d.iterdir() if f.is_file()}

    status = dict(serverId="server", project=dict(id="project"),
                  thread=dict(id=owner, parentThreadId=reviewer, environment=dict(hostId="host")))
    write("input", dict(value=1, base=base, candidate=sha, evidence=evidence))
    (root / "config").write_text('leaf_child = "child.alula.md"\nreview = ' + json.dumps(policy) + "\n")
    cmd(cli, "prepare", "merge.alula.md", "--id", "demo", "--registry", "registry.md",
        "--config", "config", "--input", "input")
    assert b"pending Review" in cmd(cli, "resume", "demo", rc=3)
    pin = digest(snap.read_bytes())
    args = ["--decision", "8", "--snapshot", pin]
    event = dict(seq=8, threadId=owner, type="client/turn/requested",
                 data=dict(source="tell", senderThreadId=reviewer,
                           input=[dict(type="text", text=f"ALULA_ACCEPT {sha} {evidence} {pin}")]))
    write("events.json", [event])
    for key in ["project", "host", "server", owner, reviewer]:
        (root / "status.json").write_text(json.dumps(status).replace(f'"{key}"', '"wrong"'))
        refused(*args)
    assert all(json.loads(line) == ["status", "--json"]
               for line in (root / "calls.jsonl").read_text().splitlines())
    write("status.json", status)
    write("events.json", [])
    refused(*args)
    write("events.json", [dict(event, seq=9)])
    refused(*args)
    write("events.json", [event])
    assert b"pending Merge" in cmd(cli, "resume", "demo", *args, rc=3)
    merge_pin = digest(snap.read_bytes())
    merge = ["--confirm-merge", "--snapshot", merge_pin]
    write("fake", dict(sha=sha, clean=True))
    refused("--signal", "merged", "fake", "--snapshot", merge_pin)
    refused(*merge)
    assert g("rev-parse", "HEAD") == base
    g("switch", "-q", "candidate")
    refused(*merge)
    g("switch", "-q", "release")
    g("merge", "--ff-only", "candidate")
    dirty = repo / "untracked"
    dirty.touch()
    refused(*merge)
    dirty.unlink()
    for path in reports:
        saved = path.read_bytes()
        path.write_bytes(saved + b" ")
        refused(*merge)
        path.write_bytes(saved)
    write("events.json", [])
    refused(*merge)
    write("events.json", [event])
    receipt = d / f"merge-{merge_pin}.json"
    receipt.write_text("{}")
    refused(*merge)
    receipt.unlink()
    reflog = g("reflog", "--format=%H")
    output = cmd(cli, "resume", "demo", *merge)
    assert b"finished Yes" in output and len(state()["seen_events"]) == 2
    assert state()["seen_events"][-1]["fingerprint"] == digest(receipt.read_bytes())
    assert json.loads(receipt.read_bytes())["head"] == sha
    refused(*merge)
    assert cmd(cli, "resume", "demo") == output
    assert g("reflog", "--format=%H") == reflog and not g("status", "--porcelain")
    print("PASS log, context, review, branch, dirty tree, reports, receipt and replay")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        proof(Path(sys.argv[1]).resolve(), Path(tmp))
