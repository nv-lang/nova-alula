"""Linux. Stop the observer at deterministic boundaries without executor test hooks."""
import fcntl
import os
from pathlib import Path
import select
import signal
import shutil
import subprocess
import sys
import tempfile
import time

cli = str(Path(sys.argv[1]).resolve())
here = Path(__file__).resolve().parent


def until(check):
    end = time.monotonic() + 8
    while not check():
        assert time.monotonic() < end, "barrier timeout"
        time.sleep(0.005)


def unlocked(lock):
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    fcntl.flock(lock, fcntl.LOCK_UN)
    return True


def arm(root, twice=False):
    for name in ("deadline.alula.md", "registry.md", "executor.toml"):
        shutil.copyfile(here / name, root / name)
    if twice:
        machine = root / "deadline.alula.md"
        text = machine.read_text()
        block = text[text.index("### Wait "):text.index("### Done ")]
        first = block.replace(" | Done |", " | Again |")
        second = block.replace("### Wait ", "### Again ")
        machine.write_text(text.replace(block, first + second))
    (root / "input.json").write_text('{"interval":1500}')
    result = subprocess.run([cli, "start", "deadline.alula.md", "--registry", "registry.md",
                             "--config", "executor.toml", "--input", "input.json"],
                            cwd=root, capture_output=True, timeout=10)
    assert result.returncode == 3, result
    key = result.stdout.decode().split()[1]
    return root / ".alula" / key


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    instance = arm(root)
    key = instance.name
    journal = instance / "inst.journal"
    initial = journal.read_bytes()
    due = int(initial.splitlines()[1].split()[2])
    expected = initial + f"resolved timer-1 applied elapsed due={due}\n".encode()
    report = f"instance {key}\n".encode()
    files = [journal, instance / "inst.snapshot", instance / "inst.events"]

    def snapshot():
        return tuple(path.read_bytes() for path in files)

    pending = snapshot()
    with (instance / "inst.lock").open("rb") as lock:
        for phase in ("sleep", "reply"):
            reader, writer = os.pipe()
            proc = subprocess.Popen([cli, "watch", key], cwd=root, stdout=writer)
            try:
                assert select.select([reader], [], [], 5)[0]
                assert os.read(reader, len(report)) == report
                until(lambda: unlocked(lock))
                assert proc.poll() is None and int(time.time() * 1000) < due
                assert snapshot() == pending, "watch advanced a sleeping machine"
                if phase == "reply":
                    # No more space for the result. The child blocks on stdout after releasing the lock.
                    size = fcntl.fcntl(writer, fcntl.F_GETPIPE_SZ)
                    assert os.write(writer, bytes(size)) == size
                    until(lambda: journal.read_bytes() == expected and unlocked(lock))
                    assert int(time.time() * 1000) >= due
                before = snapshot()
                assert proc.poll() is None
                proc.kill()
                assert proc.wait(timeout=5) == -9
                assert snapshot() == before
            finally:
                os.close(reader)
                os.close(writer)
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
    for _ in range(2):
        result = subprocess.check_output([cli, "watch", key], cwd=root, timeout=5)
        assert result == report + b"finished Done\nelapsed\n"
        assert snapshot() == before
    print("PASS killed while unlocked, killed after commit before reply, two read-only replays")

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    instance = arm(root, twice=True)
    key = instance.name
    journal = instance / "inst.journal"
    due = int(journal.read_bytes().splitlines()[1].split()[2])
    old = subprocess.Popen([cli, "watch", key], cwd=root, stdout=subprocess.PIPE)
    other = None
    try:
        assert select.select([old.stdout], [], [], 5)[0]
        assert old.stdout.readline() == f"instance {key}\n".encode()
        with (instance / "inst.lock").open("rb") as lock:
            until(lambda: unlocked(lock))
            old.send_signal(signal.SIGSTOP)
            assert os.WIFSTOPPED(os.waitpid(old.pid, os.WUNTRACED)[1])
            assert int(time.time() * 1000) < due
            other = subprocess.Popen([cli, "watch", key], cwd=root, stdout=subprocess.PIPE)
            until(lambda: b"timer timer-2 " in journal.read_bytes() and unlocked(lock))
            other.kill()
            assert other.wait(timeout=5) == -9
        files = [journal, instance / "inst.events", instance / "inst.snapshot"]
        before = tuple(file.read_bytes() for file in files)
        old.send_signal(signal.SIGCONT)
        reply, _ = old.communicate(timeout=5)
        assert old.returncode == 3 and b"timer no longer open" in reply, reply
        assert before == tuple(file.read_bytes() for file in files)
        assert b"finished Done" in subprocess.check_output([cli, "watch", key], cwd=root, timeout=5)
        assert journal.read_bytes().count(b" applied elapsed ") == 2
        print("PASS old observer cannot advance a reopened wait")
    finally:
        for proc in (old, other):
            if proc and proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    instance = arm(root)
    watcher = subprocess.Popen([cli, "watch", instance.name], cwd=root,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert select.select([watcher.stdout], [], [], 5)[0]
        assert watcher.stdout.readline() == f"instance {instance.name}\n".encode()
        with (instance / "inst.lock").open("rb") as lock:
            until(lambda: unlocked(lock))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            binding = instance / "executor.toml"
            binding.write_bytes(binding.read_bytes() + b"\n")
            paths = [instance / name for name in ("inst.snapshot", "inst.journal", "inst.events")]
            before = [path.read_bytes() for path in paths]
        _, err = watcher.communicate(timeout=6)
        assert watcher.returncode == 1 and b"artifacts changed" in err, err
        assert before == [path.read_bytes() for path in paths]
        print("PASS watcher rejects changed binding after releasing the instance lock")
    finally:
        if watcher.poll() is None:
            watcher.kill()
            watcher.wait(timeout=5)
