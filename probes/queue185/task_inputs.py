"""Independent byte-level oracle for the v3 queue. Run proof.py CLI --tasks."""
import json
import subprocess
import time


def verify_inputs(root, cli, first, entries, sha, publish, finish, pool, launches, effects):
    batch = root / "batch"
    store = batch / "independent"
    store.mkdir(parents=True)
    (batch / "run").mkdir()
    base = (first["head"] + "\n").encode()
    for name in ("base", "run/base"):
        (batch / name).write_bytes(base)
    files = ("base", "focus.owner", "plan/focus", "plan/overview", "plan/1.task",
             "plan/1.paths", "plan/1.check", "plan/accept")

    def key(directory, ok=True):
        result = subprocess.run([cli, "queue-key", directory], capture_output=True, timeout=10)
        if not ok:
            assert result.returncode == 1 and not result.stdout
            return
        expected = sha("".join(sha((directory / f).read_bytes()) for f in files).encode())
        assert result.returncode == 0 and result.stdout == (expected + "\n").encode(), result
        return expected

    def make(index, path):
        d = store / "new"
        (d / "plan").mkdir(parents=True)
        for name in files:
            (d / name).write_bytes((name + str(index) + "\n").encode())
        (d / "base").write_bytes(base)
        (d / "plan/1.paths").write_bytes(path)
        digest = key(d)
        d.rename(store / digest)
        return dict(entries[index], key=digest)

    a = make(3, b"src/a.nv\n")
    b = make(4, b"src/b.nv\n")
    conflict = make(5, b"src/a.nv\n")
    plan = dict(first, version=3, task_root=str(batch), items=[a, b])
    finish(publish(dict(plan, items=[a, conflict])), 1)
    child = make(5, b"src/a.nv/child\n")
    for group in ([a, child], [child, a]):
        finish(publish(dict(plan, items=group)), 1)
    assert not (root / ".alula/demo.current").exists()
    d = store / b["key"]
    paths = d / "plan/1.paths"
    saved = paths.read_bytes()
    for invalid in [b"", b"\n", b"a", b"a\r\n", b"/a\n", b"-a\n", b"a/../b\n",
                    b"a/.b\n", b"a//b\n", b"a\na\n", b"a\na.txt\na/b\n", b"a/b\na\n", b"a\n\n", b"a\xff\n"]:
        paths.write_bytes(invalid)
        key(d, False)
    paths.unlink()
    paths.symlink_to(d / "base")
    key(d, False)
    paths.unlink()
    paths.write_bytes(saved)
    finish(publish(plan), 0)
    for name in files:
        f = d / name
        before = f.read_bytes()
        f.write_bytes(before + b" ")
        assert json.loads(finish(pool(), 3))["observer"] == "stopped"
        assert not launches("four") and not launches("five")
        f.write_bytes(before)
    worker = pool()
    try:
        until = time.monotonic() + 12
        while not effects("five") and time.monotonic() < until:
            time.sleep(.025)
    finally:
        (root / ".alula/watch.stop").touch()
    finish(worker, 3)
    assert all(launches(n) == 1 and effects(n) == b"x" for n in ("four", "five"))
    print("PASS eight exact inputs, path conflicts, malformed paths, drift before admission, restore")
