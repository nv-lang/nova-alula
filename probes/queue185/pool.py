"""Run via proof.py CLI --pool. Only disposable repositories and process doubles."""
import json
import subprocess
import time


def exercise(root, cli, repo, pack, item, effects, launches, sha, tasks):
    slots = root / "slots"
    slots.mkdir()
    names = ["one", "two", "three", "four", "five", "six"]
    for i, name in enumerate(names):
        pack(name, str(root / name) if i < 3 else "normal", pool=slots)
    state = root / ".alula"
    current = state / "demo.current"
    (state / "current").write_text("batch")
    binding = f"owner demo batch {sha(bytes(root))} {sha(bytes(slots))}"
    (state / "pool.binding").write_text(binding)
    parent = slots / "demo.parent"
    parent.write_text(binding)
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo).decode().strip()
    entries = [dict(item(n), key=sha(n.encode())) for n in names]
    first = dict(version=2, owner="owner", session="demo", batch="batch", generation=1,
                 previous="", root=str(root), slot_root=str(slots), repo=str(repo),
                 head=head, executor=sha(cli.read_bytes()), items=entries[:4])

    def publish(plan, label="candidate"):
        path = root / label
        path.write_text(json.dumps(plan))
        return subprocess.Popen([cli, "queue-publish", path, "--sha256", sha(path.read_bytes())],
                                cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def finish(p, expected):
        out, err = p.communicate(timeout=30)
        assert p.returncode == expected, (p.args, p.returncode, out, err)
        return out

    def pool():
        return subprocess.Popen([cli, "queue-pool", "demo", "--watch-ms", "15000"], cwd=root,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def wait_for(name):
        end = time.monotonic() + 8
        while not effects(name) and time.monotonic() < end:
            time.sleep(.025)
        assert effects(name) == b"x", (name, watcher.poll(), [effects(n) for n in names])

    if tasks:
        from task_inputs import verify_inputs
        return verify_inputs(root, cli, first, entries, sha, publish, finish, pool, launches, effects)

    finish(publish(dict(first, items=entries[:3] + [dict(entries[3], artifact="f"*64)])), 1)
    foreign = root / "foreign"
    subprocess.run(["git", "clone", "-q", "--local", repo, foreign], check=True)
    finish(publish(dict(first, repo=str(foreign))), 1)
    assert not current.exists()
    finish(publish(first), 0)
    original = current.read_bytes()
    before = current.stat().st_ino
    finish(publish(first), 0)
    assert current.stat().st_ino == before
    assert subprocess.run([cli, "resume", "one"], cwd=root, capture_output=True, timeout=5).returncode
    assert not any(map(launches, names))
    second = dict(first, generation=2, previous=sha(current.read_bytes()), items=entries[:5])
    finish(publish(dict(second, previous="0"*64)), 1)
    finish(publish(dict(second, items=[dict(entries[0], key="a"*64)] + entries[1:5])), 1)
    watcher = pool()
    try:
        for name in names[:3]:
            wait_for(name)
        assert not launches("four")
        (root / "three").touch()
        wait_for("four")
        alternate = dict(second, items=entries[:2] + [dict(entries[2], action="hold")] + entries[3:5])
        writers = [publish(second), publish(alternate, "alternate")]
        assert sorted(p.wait(timeout=10) for p in writers) == [0, 1]
        wait_for("five")
        assert not (root / "one").exists() and not (root / "two").exists()
        (state / "watch.stop").touch()
    finally:
        for name in names[:3]:
            (root / name).touch()
    assert json.loads(finish(watcher, 3))["observer"] == "stopped"
    (state / "watch.stop").unlink()
    latest = current.read_bytes()
    current.write_bytes(original)
    finish(publish(first), 1)
    current.write_bytes(latest)
    third = dict(second, generation=3, previous=sha(current.read_bytes()), items=entries)
    # Simulate a crash after syncing the generation but before replacing current.
    pending = state / "demo-3.plan"
    pending.write_text(json.dumps(third))
    finish(publish(dict(third, items=entries[:5])), 1)
    assert current.read_bytes() == latest and not launches("six")
    finish(publish(third), 0)
    assert current.read_bytes() == pending.read_bytes()
    for path in [state / "stop", state / "accepted", state / "current", parent,
                 state / "pool.binding", repo / ".git/HEAD"]:
        old = path.read_bytes() if path.exists() else None
        path.write_bytes(b"0"*40)
        assert json.loads(finish(pool(), 3))["observer"] == "stopped"
        assert not launches("six")
        if old is None:
            path.unlink()
        else:
            path.write_bytes(old)
    watcher = pool()
    try:
        wait_for("six")
    finally:
        (state / "watch.stop").touch()
    finish(watcher, 3)
    assert all(launches(n) == 1 and effects(n) == b"x" for n in names)
    print("PASS pool: pinned publication, competing writers, late fifth, stop, binding, HEAD, replay")
