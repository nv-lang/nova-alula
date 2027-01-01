"""Linux acceptance for `alula queue FILE --sha256 HEX`. No services, no builds.

Two independent pack-checks publish plans; their instances are prepared in one
shared cwd and driven only through the queue command. Launches are counted by
strace, independently of what the queue reports.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import time
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "process039"))
from index_control import prepare, inventory

LIMIT = 180
from phase import DOUBLE


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(root, cli):
    repo, _ = prepare(root)
    original = inventory(repo)
    manifest = root / "queue.json"
    exe = root / "double"
    subprocess.run(["cc", "-x", "c", "-", "-o", exe], input=DOUBLE.replace("return 124;", """
        if (argv[1][0] == '/') {
            for (int i=0; i<2000 && access(argv[1], F_OK); i++) usleep(10000);
        }
        if (argv[1][0] == 'd') {
            if (fork() == 0) {
                if (setsid() < 0) _exit(8);
                int marker = open(argv[2], O_APPEND|O_WRONLY);
                if (marker < 0 || write(marker, "D", 1) != 1 || fsync(marker)) _exit(9);
                sleep(10);
                write(marker, "!", 1);
                _exit(0);
            }
            sleep(10);
        }
        return 124;
    """).encode(), check=True, timeout=30)
    pins = {}

    def pack(name, mode="normal", timeout=30000, pool=None, cwd=None, isolate=False):
        marker = root / ("effect-" + name)
        target = root / f"pack-{name}"
        grant = dict(program=str(exe), argv=[mode, str(marker)], stdin="")
        owner = dict(version=2, folder=str(repo), grants={"one": grant}, plan_id="verify",
                     checks=["one"], limits=dict(timeout_ms=timeout, stdout_limit=128, stderr_limit=128))
        profile = root / f"owner-{name}.json"
        profile.write_bytes(json.dumps(owner).encode())
        p = run(root, ["pack-checks", profile, target])
        assert p.returncode == 0 and p.programs == [str(cli)], (p.returncode, p.stderr)
        if pool:
            with (target / "executor.toml").open("a") as out:
                out.write('\nslot_root = ' + json.dumps(str(pool)) + '\n')
                if sys.argv[2:] in (["--pool"], ["--tasks"]):
                    out.write('queue_session = "demo"\n')
                if isolate:
                    out.write('slot_isolation = "cgroup-v2"\n')
        p = run(cwd or root, ["prepare", f"{target}/check_plan.alula.md", "--id", name, "--registry",
                       f"{target}/registry.md", "--config", f"{target}/executor.toml",
                       "--input", f"{target}/input.json"])
        assert p.returncode == 0, (p.returncode, p.stderr)
        assert p.programs == [str(cli)], p.stderr
        pins[name] = ((cwd or root) / ".alula" / name / "artifact").read_text()
        return target

    def instance(name):
        return root / ".alula" / name

    def launches(name):
        # Durable evidence of a handoff, read from the instance itself.
        journal = instance(name) / "inst.journal"
        if not journal.is_file():
            return 0
        return journal.read_bytes().count(b"admit process-1\n")

    def run(cwd, words):
        trace = root / "trace"
        p = subprocess.run(["strace", "-f", "-qq", "-s", "4096", "-e", "trace=execve,execveat",
                            "-o", trace, cli, *words], cwd=cwd, capture_output=True, timeout=LIMIT)
        started = []
        for line in trace.read_text().splitlines():
            if not re.search(r"\bexecve(at)?\(", line):
                continue
            match = re.match(r'\d+\s+execve\("([^"]+)",', line)
            assert match, ("unparsed exec", line)
            started.append(match[1])
        p.programs = started
        return p

    def queue(data, digest_hex=None, cwd=None, watch=None):
        body = json.dumps(data).encode() if isinstance(data, dict) else data
        manifest.write_bytes(body)
        extra = [] if watch is None else ["--watch-ms", str(watch)]
        p = run(cwd or root, ["queue", manifest.name, "--sha256", digest_hex or sha(body), *extra])
        assert p.programs[0] == str(cli) and all(f == str(exe) for f in p.programs[1:]), p.programs
        try:
            p.report = json.loads(p.stdout)
        except ValueError:
            p.report = None
        return p

    def items(p, *expected):
        # Each expectation is one status or a tuple of acceptable ones.
        assert p.report is not None and p.report.get("version") == 1, (p.stdout, p.stderr)
        rows = p.report.get("items")
        assert isinstance(rows, list) and len(rows) == len(expected), rows
        for row, status in zip(rows, expected):
            assert isinstance(row, dict) and isinstance(row.get("id"), str), row
            assert row.get("status") in ((status,) if isinstance(status, str) else status), row
        return rows

    def item(name, action="run"):
        return dict(id=name, artifact=pins.get(name, "f" * 64), action=action)

    def plan(*entries):
        return dict(version=1, items=list(entries))


    def effects(name):
        marker = root / ("effect-" + name)
        return marker.read_bytes() if marker.exists() else b""

    if sys.argv[2:] in (["--pool"], ["--tasks"]):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from pool import exercise
        return exercise(root, cli, repo, pack, item, effects, launches, sha, sys.argv[2] == "--tasks")

    if sys.argv[2:] == ["--delegated"]:
        pool = root / "pool"
        pool.mkdir()
        pack("voluntary", pool=pool, isolate=True)
        assert run(root, ["resume", "voluntary"]).returncode == 0
        observed = json.loads(run(root, ["process-status", instance("voluntary"), "process-1", "--json"]).stdout)
        assert (observed["phase"], observed["termination"], observed["exit_code"]) == ("completed", "confirmed", 124), observed
        pack("isolated", "detached", 3000, pool, isolate=True)
        data = plan(item("isolated"))
        result = queue(data)
        assert result.returncode == 1, (result.stdout, result.stderr, effects("isolated"))
        items(result, "refused")
        assert effects("isolated") == b"xD"
        path = instance("isolated")
        status = ["process-status", path, "process-1", "--json"]
        observed = json.loads(run(root, status).stdout)
        assert observed["termination"] == "confirmed" and observed["phase"] == "running", observed
        assert all(f.read_text() == "free" for f in pool.glob(".queue-[123]"))
        receipt = path / "inst.process-1.empty-v1"
        original_receipt = receipt.read_bytes()
        unrelated = (instance("voluntary") / receipt.name).read_bytes()
        assert unrelated != original_receipt
        receipt.write_bytes(unrelated)
        assert json.loads(run(root, status).stdout)["termination"] == "unconfirmed"
        assert items(queue(data), "stopped")[0]["reason"] == "termination_unconfirmed"
        assert sum(f.read_text() != "free" for f in pool.glob(".queue-[123]")) == 1
        receipt.write_bytes(original_receipt)
        for _ in range(2):
            assert queue(data).stdout == result.stdout
            assert all(f.read_text() == "free" for f in pool.glob(".queue-[123]"))
        assert launches("isolated") == 1 and effects("isolated") == b"xD"
        print("PASS delegated timeout, detached descendant, corrupt receipt, clearance and replay")
        return

    idle = queue(plan())
    assert idle.returncode == 0 and idle.report["items"] == [] and not (root / ".alula").exists()
    source = Path(__file__).resolve().parents[1] / "nested185"
    for filename in ("child.alula.md", "registry.md", "executor.toml", "input.json"):
        (root / filename).write_bytes((source / filename).read_bytes())
    lines = (source / "parent.alula.md").read_text().splitlines(True)
    (root / "parent.alula.md").write_text("".join(
        line for line in lines if not line.startswith(("| failure(reason)", "### Failed", "| Failed "))))
    prepared = run(root, ["prepare", "parent.alula.md", "--id", "gap", "--registry",
                          "registry.md", "--config", "executor.toml", "--input", "input.json"])
    assert prepared.returncode == 0, prepared.stderr
    pins["gap"] = (instance("gap") / "artifact").read_text()

    for name in ("alpha", "beta", "late", "other"):
        pack(name)
        assert not launches(name) and not effects(name)
    snapshot = instance("alpha") / "inst.snapshot"
    saved = snapshot.read_bytes()
    for damaged in (b"invalid", b"[]", b"{}", b'{"step":"1","data":"x"}',
                    b'{"step":1,"data":null}', b'{"step":1,"data":"broken"}'):
        snapshot.write_bytes(damaged)
        # A corrupt last item fails preflight for the whole queue, before beta.
        refused = queue(plan(item("beta"), item("alpha")))
        assert (refused.returncode, refused.stdout, refused.programs) == (1, b"", [str(cli)]), refused.stderr
        assert not launches("beta") and not effects("beta")
        assert snapshot.read_bytes() == damaged and not launches("alpha") and not effects("alpha")
    snapshot.write_bytes(saved)
    for args in (["queue"], ["queue", manifest], ["queue", manifest, "--sha256"]):
        assert run(root, args).returncode == 2

    gap = queue(plan(item("alpha"), item("gap")))
    assert gap.returncode == 1 and not gap.stdout and b"failure Call: violation" in gap.stderr, gap.stderr
    assert gap.programs == [str(cli)] and not effects("alpha") and not launches("alpha")
    print("PASS empty queue and uncovered failure in last item before any admission")
    ready = plan(item("alpha"), item("beta"))
    for data in (plan(item("alpha"), item("alpha")), plan(item("alpha"), {}), plan(item("beta", "fly")),
                 dict(ready, extra=1), dict(ready, version=1.5), json.dumps(ready).encode() + b"x"):
        assert queue(data).returncode == 2
    assert queue(ready, "1" * 64).returncode == 2
    assert queue(plan(item("alpha"), dict(item("beta"), artifact="0" * 64))).returncode == 1
    for damage in ("bytes", "missing", "link", "dir-link"):
        target = instance("beta")
        art = target if damage == "dir-link" else target / "artifact"
        saved = root / "saved"
        art.rename(saved)
        if damage == "bytes":
            art.write_text("0" * 64)
        if damage.endswith("link"):
            art.symlink_to(saved)
        p = queue(ready)
        assert (p.returncode, p.stdout, p.programs) == (1, b"", [str(cli)]), (damage, p.stdout, p.stderr)
        if damage != "missing":
            art.unlink()
        saved.rename(art)
        assert all(not effects(n) and not launches(n) for n in ("alpha", "beta"))
    print("PASS whole-plan preflight before admission")

    instance("late").rename(root / "hidden")
    batch = plan(item("alpha", "hold"), item("late"), item("beta"))
    p = queue(batch)
    assert p.returncode == 3, (p.returncode, p.stderr, p.stdout)
    rows = items(p, "held", "missing", "completed")
    assert rows[-1]["state"] == "Failed"  # voluntary 124 is a completed command
    assert p.programs == [str(cli), str(exe)]
    assert effects("beta") == b"x" and launches("beta") == 1 and not effects("alpha")
    (root / "hidden").rename(instance("late"))
    p = queue(batch)
    assert p.returncode == 0 and p.programs == [str(cli), str(exe)]
    items(p, "held", "completed", "completed")
    before = [inventory(instance(n)) for n in ("alpha", "beta", "late")]
    again = queue(batch)
    assert again.stdout == p.stdout and again.programs == [str(cli)]
    assert [inventory(instance(n)) for n in ("alpha", "beta", "late")] == before
    assert effects("late") == b"x" and launches("late") == 1
    assert original == inventory(repo)
    print("PASS hold, late publication, terminal replay and independent progress")

    def start(names):
        body = json.dumps(plan(*(item(n) for n in names))).encode()
        path = root / (names[0] + ".queue")
        path.write_bytes(body)
        child = subprocess.Popen([cli, "queue", path, "--sha256", sha(body)], cwd=root,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        end = time.monotonic() + 15
        while effects(names[0]) != b"x":
            if child.poll() is not None or time.monotonic() >= end:
                child.kill()
                raise AssertionError(child.communicate(timeout=10))
            time.sleep(.01)
        return child, path

    workers = []
    try:
        # The first two effects stay in flight. A third worker may take the
        # fourth and fifth items as soon as the preceding claim is released.
        for n in ("one", "two", "three"):
            pack(n, str(root / ("release-" + n)))
        for n in ("four", "five"):
            pack(n)
        instance("five").rename(root / "hidden")
        for n in ("one", "two", "three"):
            workers.append(start([n])[0])
        batch = plan(*(item(n) for n in ("one","two","three","four","five")))
        p = queue(batch)
        assert p.returncode == 3 and p.programs == [str(cli)], (p.stderr, p.stdout)
        rows = items(p, "stopped", "stopped", "stopped", "stopped", "missing")
        assert [r["reason"] for r in rows[:4]] == ["busy"] * 3 + ["capacity"], rows
        assert not launches("four") and not effects("four")
        (root / "release-three").touch()
        assert workers[-1].wait(timeout=15) == 0
        items(queue(batch), "stopped", "stopped", "completed", "completed", "missing")
        (root / "hidden").rename(instance("five"))
        items(queue(batch), "stopped", "stopped", "completed", "completed", "completed")
        assert all(w.poll() is None for w in workers[:2])
        for n in ("one","two","three","four","five"):
            assert launches(n) == 1 and effects(n) == b"x", n
    finally:
        for n in ("one","two","three"):
            (root / ("release-" + n)).touch(exist_ok=True)
        for w in workers:
            w.wait(timeout=25)
    assert queue(batch).returncode == 0
    print("PASS three slots, five tasks, late fifth completed ahead of two held processes")

    pack("pause", str(root / "continue"))
    proc, path = start(["pause", "alpha"])
    path.write_bytes(b"{}")
    (root / "continue").touch()
    assert proc.wait(timeout=15) == 1
    assert launches("alpha") == 0 and not effects("alpha")
    print("PASS plan withdrawn between effects")

    # Bounded observation emits one final report. Use the same effect double
    # and trace parser as the single-pass checks above.
    for bad in ("0", "-1", "1.5", "x", "86400001", "01"):
        p = queue(plan(), watch=bad)
        assert p.returncode == 2 and not p.stdout and p.programs == [str(cli)]
    for ms in (1, 86400000):
        p = queue(plan(), watch=ms)
        assert p.returncode == 0 and p.report["items"] == []
    pack("arrival")
    hidden = root / "unpublished"
    instance("arrival").rename(hidden)
    waiting = plan(item("beta"), item("alpha", "hold"), item("arrival"))
    stable = inventory(instance("beta"))
    started = time.monotonic()
    p = queue(waiting, watch=1200)
    assert p.returncode == 3 and p.programs == [str(cli)] and time.monotonic() - started >= 1.1
    items(p, "completed", "held", "missing")
    assert inventory(instance("beta")) == stable
    print("PASS watch bounds, empty, held and stable waiting without launches")

    fixture = Path(__file__).resolve().parents[1] / "deadline"
    p = run(root, ["prepare", fixture / "deadline.alula.md", "--id", "wait",
                   "--registry", fixture / "registry.md", "--config", fixture / "executor.toml",
                   "--input", fixture / "input.json"])
    assert p.returncode == 0, p.stderr
    pins["wait"] = (instance("wait") / "artifact").read_text()
    timer = plan(item("wait"))
    assert items(queue(timer), "stopped")[0]["reason"] == "timer"
    prior = inventory(instance("wait"))
    assert items(queue(timer, watch=400), "stopped")[0]["reason"] == "timer"
    assert inventory(instance("wait")) == prior
    assert items(queue(timer, watch=10000), "completed")[0]["state"] == "Done"
    print("PASS timer expires once without writing idle restarts")

    def observe(data):
        body = json.dumps(data).encode()
        manifest.write_bytes(body)
        return subprocess.Popen([cli, "queue", manifest, "--sha256", sha(body), "--watch-ms", "20000"],
                                cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    for withdraw in (True, False):
        # Wait for the first item to finish, then publish the second or
        # withdraw the pin. The same CLI must observe that change.
        lead = "first" if withdraw else "second"
        pack(lead)
        child = observe(plan(item(lead), item("arrival")))
        try:
            end = time.monotonic() + 10
            while not effects(lead):
                assert child.poll() is None and time.monotonic() < end
                time.sleep(.02)
            time.sleep(.6)
            assert child.poll() is None
            if withdraw:
                manifest.write_bytes(b"{}")
            else:
                hidden.rename(instance("arrival"))
            out, err = child.communicate(timeout=10)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=10)
        assert launches(lead) == 1 and effects(lead) == b"x"
        if withdraw:
            assert child.returncode == 1 and not out and not effects("arrival"), (out, err)
        else:
            assert child.returncode == 0 and not err, (out, err)
            assert [r["status"] for r in json.loads(out)["items"]] == ["completed", "completed"]
            assert launches("arrival") == 1 and effects("arrival") == b"x"
    print("PASS watch withdrawal and late publication with no CLI restart")

    pool = root / "pool"
    second = root / "second"
    pool.mkdir()
    second.mkdir()
    pack("expired", "sleep", 1500, pool)
    pack("neighbor", pool=pool, cwd=second)
    pack("direct", pool=pool, cwd=second)
    expired = plan(item("expired"))
    p = queue(expired)
    row, = items(p, "stopped")
    assert p.returncode == 3 and row["reason"] == "termination_unconfirmed", p.stdout
    assert row["request"] == "process-1" and effects("expired") == b"x"
    assert queue(expired).stdout == p.stdout
    journal = instance("expired") / "inst.journal"
    saved = journal.read_bytes()
    journal.unlink()
    assert queue(expired).stdout == p.stdout
    journal.write_bytes(saved)
    watcher = None
    held = []
    try:
        for name in ("left", "right"):
            pack(name, str(root / "release-pair"), pool=pool)
            held.append(start([name])[0])
        assert run(second, ["resume", "direct"]).returncode == 3
        assert not effects("direct")
        cross = plan(item("neighbor"))
        manifest.write_bytes(json.dumps(cross).encode())
        def other_queue():
            return run(second, ["queue", manifest, "--sha256", sha(manifest.read_bytes())])
        blocked = other_queue()
        assert blocked.returncode == 3 and b"capacity" in blocked.stdout and not effects("neighbor")
        watcher = subprocess.Popen([cli, "queue", manifest, "--sha256", sha(manifest.read_bytes()),
                                    "--watch-ms", "15000"], cwd=second, stdout=subprocess.PIPE)
        time.sleep(.5)
        assert watcher.poll() is None and not effects("neighbor")
    finally:
        (root / "release-pair").touch()
        for w in held:
            assert w.wait(timeout=25) == 0
    out, _ = watcher.communicate(timeout=20)
    assert watcher.returncode == 0 and json.loads(out)["items"][0]["status"] == "completed"
    assert effects("neighbor") == b"x"
    assert run(second, ["resume", "direct"]).returncode == 0
    assert other_queue().returncode == 0
    assert effects("direct") == effects("neighbor") == effects("expired") == b"x"
    assert sum(f.read_text() != "free" for f in pool.glob(".queue-[123]")) == 1
    print("PASS quarantine, shared capacity across roots, direct resume and queue")

    pack("lost", "lost")
    proc, path = start(["lost"])
    proc.kill()
    proc.wait(timeout=15)
    for _ in range(2):
        p = queue(plan(item("lost"), item("other")))
        assert p.returncode == 3, (p.stdout, p.stderr)
        rows = items(p, "stopped", "completed")
        assert rows[0]["reason"] == "unknown" and rows[0]["request"] == "process-1", rows
        assert rows[0]["state"], rows
        if _ == 0:
            lost_files = inventory(instance("lost"))
        else:
            assert inventory(instance("lost")) == lost_files
        assert launches("lost") == launches("other") == 1
        assert effects("lost") == effects("other") == b"x"
        claims = [f.read_text() for f in (root / ".alula").glob(".queue-[123]")]
        assert sum(v != "free" for v in claims) == 1
    assert original == inventory(repo)
    print("PASS lost response retains claim, independent task continues, no replay")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), Path(sys.argv[1]).resolve(strict=True))
