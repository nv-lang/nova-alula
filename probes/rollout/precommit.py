"""Linux crash barrier in a disposable build only. Run inside a Nova build slot."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]


def build(root):
    # Copy only compiler inputs. Never place a failure switch in a deployed host.
    for name in ("nova.toml", "nova.lock.toml"):
        shutil.copyfile(ROOT / name, root / name)
    shutil.copytree(ROOT / "src", root / "src")
    fixture = root / "probes/rollout"
    fixture.mkdir(parents=True)
    for name in ("main.nv", "nova.toml", "nova.lock.toml"):
        shutil.copyfile(ROOT / "probes/rollout" / name, fixture / name)
    disk = root / "src/durable/disk.nv"
    source = disk.read_text()
    publish = "    publish(tmp, path, break_folder)"
    assert source.count(publish) == 1
    # The private build stalls only after the temporary file has been synced
    # and closed. The normal executable must recover without this barrier.
    barrier = '''    ro after = (read_opt("./after")?).is_some()
    if (nonce == "pending" && !after) || (nonce == "schedule" && after && data.to_str_lossy().starts_with("state done")) {
        ro _ = write_whole("./barrier", data, "signal")?
        while true {}
    }
'''
    disk.write_text(source.replace(publish, barrier + publish))
    binary = root / "paused"
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-f", "src", "probes", "nova.toml", "nova.lock.toml"], cwd=root, check=True)
    subprocess.run(["nova", "build", "main.nv", "--toolchain", "clang", "--timeout", "600",
                    "-o", binary], cwd=fixture, check=True, timeout=660)
    return binary


def proof(root, normal, paused):
    state = root / "alias"
    state.mkdir()

    def call(*args):
        return subprocess.check_output([normal, *args], cwd=state, text=True, timeout=10).strip()

    first = call("change", "10000", "").split()[1]
    key = "interrupted"
    final = state / ("assignment-" + sha256(key.encode()).hexdigest())
    pending = final.with_name(final.name + ".pending.tmp")
    child = subprocess.Popen([paused, "open", "10000", first, key, "input"], cwd=state)
    try:
        until = time.monotonic() + 15
        marker = state / "barrier"
        while not marker.exists():
            assert child.poll() is None and time.monotonic() < until
            time.sleep(.005)
        assert marker.read_bytes() == pending.read_bytes() and pending.stat().st_size > 0
        # A concurrent administrator cannot change policy while the writer owns the alias.
        assert call("change", "0", first) == "error rollout unavailable or busy"
        assert not final.exists()
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
    assert child.returncode == -9 and not final.exists()
    abandoned = pending.read_bytes()
    second = call("change", "0", first).split()[1]
    assert call("open", "10000", first, key, "input") == "error stale rollout revision"
    assert not final.exists()
    assert call("open", "0", second, key, "input") == "assigned old false"
    assert final.read_bytes() != abandoned and not pending.exists()
    assert call("open", "0", second, key, "input") == "assigned old true"
    print("PASS SIGKILL before publication, competing change, rollback and stale writer")


def schedule_crash(root, normal, paused, after):
    state = root / ("after-policy" if after else "before-policy")
    state.mkdir()
    if after:
        (state / "after").touch()
    initial = subprocess.check_output(
        [normal, "change", "0", "", "-", "-", "old", "reader", "new", "reader"],
        cwd=state, text=True, timeout=10).split()[1]
    args = ["tick", "0", initial]
    policy = state / "policy"
    record = state / "schedule.record"
    child = subprocess.Popen([paused, *args], cwd=state)
    try:
        until = time.monotonic() + 15
        while not (state / "barrier").exists():
            assert child.poll() is None and time.monotonic() < until
            time.sleep(.005)
        assert record.read_text().startswith("state open\n")
        committed = policy.read_text()
        assert (committed != initial) == after
        busy = subprocess.check_output([normal, *args], cwd=state, timeout=10)
        assert busy.startswith(b"held schedule busy")
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
    assert child.returncode == -9
    result = subprocess.check_output([normal, *args], cwd=state, timeout=10)
    current = policy.read_text()
    assert current != initial and result == f"applied {current}\n".encode()
    if after:
        assert current == committed
    saved = record.read_bytes()
    assert saved.startswith(b"state done\n")
    assert subprocess.check_output([normal, *args], cwd=state, timeout=10) == result
    assert policy.read_text() == current and record.read_bytes() == saved
    print("PASS scheduler SIGKILL", state.name)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        normal = Path(sys.argv[1]).resolve(strict=True)
        paused = build(work)
        proof(work, normal, paused)
        for after in (False, True):
            schedule_crash(work, normal, paused, after)
