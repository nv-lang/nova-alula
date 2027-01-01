"""Linux queue-origin acceptance. Optional arguments: bare Git and Pilot task."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

if not __debug__ or len(sys.argv) not in (2, 4):
    raise SystemExit("python3 -IB freeze.py CLI [BARE TASK]")
cli = Path(sys.argv[1]).resolve(strict=True)
fields = "base focus.owner plan/focus plan/overview plan/1.task plan/1.paths plan/1.check plan/accept".split()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def key(data):
    return sha("".join(sha(data[k]) for k in fields).encode())


def case(root, resolution):
    repo, slots, batch = root / "repo", root / "slots", root / "batch"
    state = root / ".alula"
    slots.mkdir()
    (batch / "run").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", repo], check=True)

    def git(*args, data=None, cwd=repo):
        return subprocess.check_output(["git", *args], cwd=cwd, input=data, timeout=60)

    if len(sys.argv) == 4:
        bare, task = map(Path, sys.argv[2:])
        raw = {k: (task / k).read_bytes() for k in fields}
        source = {k: (task / "resolution" / k).read_bytes() for k in fields}
        assert key(raw) == task.name and key(source) == "653fde1050ebaab390c59ec5a37efc39107c812a7a0cf0796e620115eb7a0537"
        head = raw["base"].decode().strip()
        owner = raw["focus.owner"].decode().strip()
        patch = (task / "resolution/plan/1.patch").read_bytes()
        assert sha(patch) == "4113ca5d904aad9cdee29aad0f2ae98ac9b683ff8fc7c8f91961a8f0dffb5d29"
        tree = "092e65b4ef402953bd841562fb2a691e39cebd75"
        # write-tree also checks siblings in every rebuilt directory.
        ids = [head.encode(), git("rev-parse", head+"^{tree}", cwd=bare).strip()]
        paths = raw["plan/1.paths"].decode().splitlines()
        parents = sorted({str(d) for path in paths for d in Path(path).parents})
        for opts in [["-r", "-d", head]] + [[head if d == "." else head+":"+d] for d in parents]:
            rows = git("ls-tree", *opts, cwd=bare).splitlines()
            ids.extend(row.split()[2] for row in rows if not row.startswith(b"160000 "))
        pack = git("pack-objects", "--stdout", cwd=bare, data=b"\n".join(ids)+b"\n")
        git("unpack-objects", data=pack)
        (repo / ".git/HEAD").write_bytes(raw["base"])
        # Empty checkout for the held instance. checked_tree builds its own index from HEAD.
        git("read-tree", "--empty")
    else:
        owner = "coord"
        for name in ("a", "b"):
            (repo / name).write_text("before\n")
        git("add", ".")
        git("-c", "user.name=test", "-c", "user.email=t@example.org", "commit", "-qm", "base")
        head = git("rev-parse", "HEAD").decode().strip()
        (repo / "a").write_text("after\n")
        patch = git("diff", "--binary")
        git("add", "a")
        tree = git("write-tree").decode().strip()
        git("restore", "--source=HEAD", "--staged", "--worktree", "a")
        (repo / "b").write_text("after\n")
        outside = git("diff", "--binary")
        git("add", "b")
        outside_tree = git("write-tree").decode().strip()
        git("restore", "--source=HEAD", "--staged", "--worktree", "b")
        raw = {k: (k+"\n").encode() for k in fields}
        raw.update({"base": (head+"\n").encode(), "focus.owner": b"coord\n", "plan/1.paths": b"a\n"})
        source = dict(raw, **{"plan/focus": b"resolved\n"}) if resolution else raw

    task = batch / "independent" / key(raw)
    origin = task / "resolution" if resolution else task
    for folder, contents in ((task, raw), (origin, source)):
        (folder / "plan").mkdir(parents=True, exist_ok=True)
        for k, v in contents.items():
            (folder / k).write_bytes(v)
    delta = origin / "plan/1.patch"
    delta.write_bytes(patch)
    for k in ("base", "run/base"):
        (batch / k).write_bytes(raw["base"])

    def run(*args, rc=0):
        p = subprocess.run([cli, *args], cwd=root, capture_output=True, timeout=60)
        assert p.returncode == rc, (args, p.returncode, p.stdout, p.stderr)
        if rc:
            assert not p.stdout
        return p.stdout

    exe = root / "effect"
    exe.write_text("#!/bin/sh\ntouch "+str(root / "ran")+"\n")
    exe.chmod(0o700)
    profile = dict(version=2, folder=str(repo), grants={"one": dict(program=str(exe), argv=[], stdin="")},
                   plan_id="verify", checks=["one"], limits=dict(timeout_ms=30000, stdout_limit=128, stderr_limit=128))
    (root / "owner.json").write_text(json.dumps(profile))
    run("pack-checks", root / "owner.json", root / "pack")
    with (root / "pack/executor.toml").open("a") as f:
        f.write(f'\nslot_root = "{slots}"\nqueue_session = "demo"\n')
    run("prepare", "pack/check_plan.alula.md", "--id", "one", "--registry", "pack/registry.md",
        "--config", "pack/executor.toml", "--input", "pack/input.json")
    state.chmod(0o700)
    (state / "current").write_text("batch")
    binding = f"{owner} demo batch {sha(bytes(root))} {sha(bytes(slots))}"
    (state / "pool.binding").write_text(binding)
    (slots / "demo.parent").write_text(binding)
    freeze = dict(kind="CoordinatorFreeze", wave=1, slot=1, attempt=1, resolution=resolution,
                  source=key(source), git=sha(Path("/usr/bin/git").read_bytes()), patch=sha(patch),
                  rights=sha(source["plan/1.paths"]), tree=tree)
    item = dict(id="one", artifact=(state / "one/artifact").read_text(), action="hold", key=key(raw), origin=freeze)
    plan = dict(version=4, owner=owner, session="demo", batch="batch", generation=1, previous="",
                root=str(root), slot_root=str(slots), repo=str(repo), head=head, executor=sha(cli.read_bytes()),
                task_root=str(batch), items=[item])

    def publish(obj, rc=0):
        payload = json.dumps(obj).encode()
        (root / "candidate").write_bytes(payload)
        run("queue-publish", "candidate", "--sha256", sha(payload), rc=rc)
        return sha(payload)

    def observe(pin, rc=0):
        out = run("queue-origin", "demo", "one", "--sha256", pin, rc=rc)
        if not rc:
            assert out == (sha(f"alula-coordinator-freeze-v1\n{pin}\none".encode())+"\n").encode()

    def inventory():
        return {p: sha(p.read_bytes()) for base in (repo, state / "one") for p in base.rglob("*") if p.is_file()}

    before = inventory()
    observe("0"*64, 3)
    for name in ("git", "source", "rights", "tree", "patch", "kind", "unexpected", "attempt"):
        bad = dict(freeze, **{name: 0 if name == "attempt" else "0"*len(str(freeze.get(name, "x")))})
        publish(dict(plan, items=[dict(item, origin=bad)]), 2 if name in ("kind", "unexpected", "attempt") else 1)
    publish(dict(plan, items=[dict(item, action="run")]), 2)
    publish(dict(plan, items=[dict(item, origin=dict(freeze, slot=2))]), 2)
    if resolution:
        widened = dict(source)
        widened["plan/1.paths"] += b"extra\n"
        rights = origin / "plan/1.paths"
        rights.write_bytes(widened["plan/1.paths"])
        bad = dict(freeze, source=key(widened), rights=sha(rights.read_bytes()))
        publish(dict(plan, items=[dict(item, origin=bad)]), 1)
        rights.write_bytes(source["plan/1.paths"])
    if len(sys.argv) == 2:
        delta.write_bytes(outside)
        bad = dict(freeze, patch=sha(outside), tree=outside_tree)
        publish(dict(plan, items=[dict(item, origin=bad)]), 1)
        delta.write_bytes(patch)
    assert not (state / "demo.current").exists()
    pin = publish(plan)
    assert pin == publish(plan)
    observe(pin)
    observe("0"*64, 3)
    run("queue-origin", "demo", "missing", "--sha256", pin, rc=3)
    pending = state / "demo-2.plan"
    pending.write_bytes(b"pending")
    observe(pin, 3)
    pending.unlink()
    state.chmod(0o755)
    observe(pin, 3)
    state.chmod(0o700)
    for path in (delta, origin / "focus.owner", task / "plan/1.paths", state / "demo-1.plan",
                 state / "demo.current", state / "pool.binding", slots / "demo.parent", root / "pack/grant.json",
                 state / "one/artifact", state / "one/inst.snapshot"):
        saved = path.read_bytes()
        path.write_bytes(b"invalid")
        observe(pin, 3)
        path.write_bytes(saved)
    (state / "stop").touch()
    observe(pin, 3)
    (state / "stop").unlink()
    observe(pin)
    next_plan = dict(plan, generation=2, previous=pin)
    plain = {k: v for k, v in item.items() if k != "origin"}
    publish(dict(next_plan, version=3, items=[plain]), 1)
    publish(dict(next_plan, items=[dict(item, origin=dict(freeze, attempt=2))]), 1)
    pin2 = publish(next_plan)
    observe(pin, 3)
    observe(pin2)
    assert inventory() == before and not (root / "ran").exists()
    assert not list(state.glob("delta-*"))
    print("PASS", head, tree, "resolution", resolution)


for mode in ([True] if len(sys.argv) == 4 else [False, True]):
    with tempfile.TemporaryDirectory() as tmp:
        case(Path(tmp), mode)
