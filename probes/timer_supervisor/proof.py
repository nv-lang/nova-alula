"""Real CLI checks of `poll-timer` and tools/watch_timers.py from an empty private directory.

usage: python3 -I probes/timer_supervisor/proof.py /abs/alula

`alula poll-timer ID` takes the instance lock, advances at most one timer and returns at once:
0 and silence when there was nothing to do (skipped) or the machine completed, 3 with
`wake UNIX_MS` for a sole timer or `pending` when the work is still pending, 4 when another
owner holds the instance. A silent 0 is told apart by the journal and the snapshot. Every check compares the bytes of the instance directory before and after.
"""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
DEADLINE = HERE.parent / "deadline"
MACHINE = "deadline.alula.md"
WATCHER = HERE.parent.parent / "tools" / "watch_timers.py"
INTERVAL_MS = 1500
HOLD = 20  # seconds; bounds a call or a wait that must end much earlier
STATE_FILES = ("inst.journal", "inst.snapshot", "inst.events")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def now_ms():
    return time.time_ns() // 1_000_000


class Probe:
    def __init__(self, cli, root):
        self.cli = cli
        self.root = root
        for name in (MACHINE, "registry.md", "executor.toml"):
            shutil.copyfile(DEADLINE / name, root / name)
        text = (DEADLINE / MACHINE).read_text()
        block = text[text.index("### Wait "):text.index("### Done ")]
        (root / "twice.alula.md").write_text(
            text.replace(block, block.replace(" | Done |", " | Again |")
                         + block.replace("### Wait ", "### Again ")))

    def invoke(self, *args, timeout=HOLD):
        return subprocess.run([self.cli, *args], cwd=self.root, timeout=timeout,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def run(self, *args, expected=0, timeout=HOLD):
        result = self.invoke(*args, timeout=timeout)
        require(result.returncode == expected,
                f"{args}: expected exit {expected}, got {result.returncode}: "
                f"{result.stdout!r} {result.stderr.decode(errors='replace').strip()}")
        return result.stdout

    def instance(self, name):
        return self.root / ".alula" / name

    def tree(self, name):
        """Every file of the instance directory with its bytes."""
        return {p.relative_to(self.instance(name)).as_posix(): p.read_bytes()
                for p in sorted(self.instance(name).rglob("*")) if p.is_file()}

    def journal(self, name):
        return (self.instance(name) / "inst.journal").read_bytes().splitlines()

    def arm(self, label, machine=MACHINE, interval=INTERVAL_MS):
        """Start one instance: the timer is the only open request, its term is on the disk, code 3."""
        before = now_ms()
        (self.root / "input.json").write_text(f'{{"interval":{interval}}}')
        try:
            out = self.run("start", machine, "--registry", "registry.md", "--config", "executor.toml",
                           "--input", "input.json", expected=3)
        finally:
            (self.root / "input.json").unlink()
        lines = out.decode().splitlines()
        require(len(lines) == 2 and lines[0].startswith("instance "), f"{label}: wrong start report")
        name = lines[0].split()[1]
        match = re.fullmatch(r"waiting timer-1 until (\d+) - resume \S+", lines[1])
        require(match is not None, f"{label}: wrong waiting report {lines[1]!r}")
        at = int(match[1])
        require(interval <= at - before <= interval + 8000, f"{label}: term is not now + interval ({at - before} ms)")
        require(self.journal(name) == [b"intend timer-1", f"timer timer-1 {at} timer-1".encode()],
                f"{label}: the term is not on the disk before the start returned")
        return name, at

    def poll(self, name):
        return self.invoke("poll-timer", name)

    @staticmethod
    def stderr_text(result):
        return result.stderr.decode(errors="replace").strip()

    def verdict(self, result, name):
        """The report without its optional `instance ID` line: at most one line of text."""
        lines = result.stdout.decode(errors="replace").splitlines()
        if lines and lines[0] == f"instance {name}":
            lines = lines[1:]
        require(len(lines) <= 1, f"poll-timer {name}: extra output {result.stdout!r}")
        return lines[0].strip() if lines else ""

    def pending(self, name, at, label):
        result = self.poll(name)
        require(result.returncode == 3 and self.verdict(result, name) == f"wake {at}",
                f"{label}: expected exit 3 `wake {at}`, got {result.returncode} "
                f"{result.stdout!r} {result.stderr.decode(errors='replace').strip()}")
        require(now_ms() < at, f"{label}: the timer was answered before its term")
        return result

    def untouched(self, name, before, label):
        after = self.tree(name)
        require(after == before, f"{label}: the instance directory changed: "
                f"{sorted(k for k in set(after) | set(before) if after.get(k) != before.get(k))}")

    def finished(self, name, at, label):
        """Completed by `poll-timer`: silent exit 0, one resolution, nothing else written."""
        result = self.poll(name)
        require(result.returncode == 0 and self.verdict(result, name) == "",
                f"{label}: expected silent exit 0, got {result.returncode} "
                f"{result.stdout!r} {result.stderr.decode(errors='replace').strip()}")
        self.verify_final(name, at, label)
        return result

    def verify_final(self, name, at, label):
        lines = self.journal(name)
        resolved = [line for line in lines if line.startswith(b"resolved ")]
        require(lines[:2] == [b"intend timer-1", f"timer timer-1 {at} timer-1".encode()]
                and resolved == [f"resolved timer-1 applied elapsed due={at}".encode()],
                f"{label}: the journal does not show one term and exactly one elapsed\n"
                + b"\n".join(lines).decode(errors="replace"))
        codes = [row["event"]["code"] for row in self.events(name, "")]
        require(codes.count("machine_finished") == 1,
                f"{label}: expected one terminal event, got {codes}")
        kinds = [row["event"]["params"]["kind"] for row in self.events(name, "event_accepted")
                 if row["event"]["params"]["kind"] != "input"]
        require(kinds == ["answered"], f"{label}: one elapsed answer must reach the machine, got {kinds}")
        engine = self.snapshot(name)
        require(engine["state"]["state"] == "Done" and engine["state"]["data"]["fields"]["wakes"] == 1
                and engine["final_text"] == "elapsed" and not engine["open_requests"]
                and engine["closed"] == ["timer-1"], f"{label}: wrong durable final state")

    def events(self, name, code):
        return [row for row in (json.loads(line) for line in
                (self.instance(name) / "inst.events").read_text().splitlines())
                if row["event"]["code"].startswith(code)]

    def snapshot(self, name):
        return json.loads(json.loads((self.instance(name) / "inst.snapshot").read_bytes())["data"])

    def run_watcher(self, *options):
        result = subprocess.run([sys.executable, "-I", str(WATCHER), self.cli, *options],
                                cwd=self.root, capture_output=True, text=True, timeout=HOLD)
        return result.returncode, result.stdout, result.stderr

    def watcher(self):
        return subprocess.Popen([sys.executable, "-I", str(WATCHER), self.cli, "--interval-ms", "100",
                                 "--workers", "3"], cwd=self.root, stdout=subprocess.DEVNULL)

    def await_done(self, armed, watchers):
        end = time.monotonic() + 40
        while not all(self.snapshot(name)["final_kind"] == "answer" for name, _ in armed):
            require(all(w.poll() is None for w in watchers), "supervisor exited")
            require(time.monotonic() < end, "supervisor did not finish")
            time.sleep(0.1)
        for name, at in armed:
            self.verify_final(name, at, "continuous")


def main(cli):
    with tempfile.TemporaryDirectory() as work:
        probe = Probe(cli, Path(work))

        # No premature writes: before the term the sole timer is reported, not answered.
        name, at = probe.arm("early", interval=3000)
        before = probe.tree(name)
        for _ in range(3):
            probe.pending(name, at, "early")
            probe.untouched(name, before, "early poll")
        code, out, err = probe.run_watcher("--once")
        require(code == 0 and f"pending {name} until {at}" in out, (code, out, err))
        probe.untouched(name, before, "one pass before the term")
        print("PASS early poll reports the term and writes nothing", flush=True)

        while now_ms() < at + 50:
            time.sleep(0.01)
        probe.finished(name, at, "due")
        finished = probe.tree(name)
        for _ in range(3):
            result = probe.poll(name)
            require(result.returncode == 0 and probe.verdict(result, name) == "",
                    f"replay: {result.returncode} {result.stdout!r}")
        require(probe.run_watcher("--once")[0] == 0, "a pass over a finished store failed")
        probe.untouched(name, finished, "finished instance")
        print("PASS due timer completes once; finished instance is never rewritten", flush=True)

        # Prepared work: the input is prepared, nothing was dispatched, there is no timer to advance.
        (probe.root / "input.json").write_text(f'{{"interval":{INTERVAL_MS}}}')
        prepared = probe.run("prepare", MACHINE, "--id", "prepared", "--registry", "registry.md",
                             "--config", "executor.toml", "--input", "input.json").decode()
        (probe.root / "input.json").unlink()
        prepared_name = "prepared" if probe.instance("prepared").is_dir() else prepared.split()[1]
        frozen = probe.tree(prepared_name)
        require("inst.journal" not in frozen, "prepare admitted a timer")
        result = probe.poll(prepared_name)
        require(result.returncode in (0, 3)
                and probe.verdict(result, prepared_name) == ("" if result.returncode == 0 else "pending"),
                f"prepared: {result.returncode} {result.stdout!r}")
        require(probe.run_watcher("--once")[0] == 0, "prepared work fails the watcher")
        probe.untouched(prepared_name, frozen, "prepared work")
        print(f"PASS prepared work is left alone (exit {result.returncode})", flush=True)

        # A machine with two consecutive timers: one call advances at most one timer.
        twice, first = probe.arm("twice", machine="twice.alula.md")
        calls = 0
        while now_ms() < first + 2 * INTERVAL_MS + 5000:
            result = probe.poll(twice)
            calls += 1
            if result.returncode == 0:
                break
            # Pending: the report names the term that is last on the disk, and the disk did not move.
            wake = re.fullmatch(r"wake (\d+)", probe.verdict(result, twice))
            require(wake is not None and probe.journal(twice)[-1] == f"timer timer-2 {wake[1]} timer-2".encode()
                    or wake is not None and probe.journal(twice) == [b"intend timer-1", f"timer timer-1 {wake[1]} timer-1".encode()],
                    f"twice: pending call {calls}, got {result.returncode} "
                    f"{result.stdout!r} {probe.stderr_text(result)}")
            time.sleep(0.05)
        lines = probe.journal(twice)
        timers = [int(l.split()[2]) for l in lines if l.startswith(b"timer ")]
        require(result.returncode == 0 and len(timers) == 2 and timers[1] - timers[0] >= INTERVAL_MS
                and len([l for l in lines if l.startswith(b"resolved ")]) == 2,
                f"twice: {calls} calls, journal\n" + b"\n".join(lines).decode(errors="replace"))
        codes = [row["event"]["code"] for row in probe.events(twice, "")]
        require(codes.count("machine_finished") == 1, f"twice: terminal event count {codes}")
        print(f"PASS two timers advance one per call, the second keeps a full interval ({calls} calls)",
              flush=True)

        # Busy: another owner holds the lock of the instance.
        name, at = probe.arm("busy")
        pending = probe.tree(name)
        with (probe.instance(name) / "inst.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = probe.poll(name)
            require(result.returncode == 4, f"busy: expected exit 4, got {result.returncode} "
                    f"{result.stdout!r} {result.stderr!r}")
            probe.untouched(name, pending, "busy poll")
            free, free_at = probe.arm("free")
            while now_ms() < max(at, free_at) + 50:
                time.sleep(0.01)
            code, out, err = probe.run_watcher("--once")
            require(code == 0 and f"busy {name}" in out, (code, out, err))
            probe.untouched(name, pending, "busy instance in a pass")
            probe.verify_final(free, free_at, "free instance beside a busy one")
        probe.finished(name, at, "busy released")
        print("PASS busy is exit 4 without writes; the locked instance does not stop the others",
              flush=True)

        # Invalid isolation: a broken directory, invalid journals and an unknown id get nothing written.
        name, at = probe.arm("invalid")
        while now_ms() < at + 50:
            time.sleep(0.01)
        broken = probe.root / ".alula" / "broken"
        broken.mkdir()
        junk = b"intend timer-1\ntimer timer-1 1 other\n"
        (broken / "inst.journal").write_bytes(junk)
        unknown = probe.poll("i-0-unknown")
        require(unknown.returncode in (1, 2) and not probe.instance("i-0-unknown").exists(),
                f"unknown id: {unknown.returncode} {unknown.stdout!r}")
        code, out, err = probe.run_watcher("--once")
        require(code == 1 and "error broken" in out, (code, out, err))
        require((broken / "inst.journal").read_bytes() == junk
                and [p.name for p in broken.iterdir()] == ["inst.journal"], "broken directory changed")
        probe.verify_final(name, at, "valid instance beside a broken one")
        before = probe.tree(name)
        damaged_names = []
        for bad in ("admit timer-1", "timer timer-1 1 other", "timer timer-1 0 timer-1"):
            foreign, _ = probe.arm("invalid journal")
            damaged_names.append(foreign)
            path = probe.instance(foreign) / "inst.journal"
            path.write_bytes(f"intend timer-1\n{bad}\n".encode())
            frozen = probe.tree(foreign)
            result = probe.poll(foreign)
            require(result.returncode not in (0, 3, 4) and result.stdout == b""
                    and probe.tree(foreign) == frozen, f"{bad!r}: {result.returncode} {result.stdout!r}")
        probe.untouched(name, before, "valid instance beside invalid journals")
        # The damaged instances fail every later pass; they are removed now that they are checked.
        shutil.rmtree(broken)
        for damaged in damaged_names:
            shutil.rmtree(probe.instance(damaged))
        print("PASS unknown id, broken directory and invalid journals are isolated", flush=True)

        # Competing supervisors: every timer is answered exactly once.
        # Both passes start after the terms: every instance is taken by one pass, the other sees busy or finished.
        armed = [probe.arm(f"race{n}", interval=200) for n in range(3)]
        while now_ms() < max(at for _, at in armed) + 50:
            time.sleep(0.01)
        with ThreadPoolExecutor(max_workers=2) as pool:
            passes = list(pool.map(lambda _: probe.run_watcher("--once", "--workers", "3"), range(2)))
        require(all(code == 0 for code, _, _ in passes), passes)
        for name, at in armed:
            probe.verify_final(name, at, "competing passes")
        print("PASS concurrent passes", flush=True)

    with tempfile.TemporaryDirectory() as work:
        probe = Probe(cli, Path(work))
        armed = [probe.arm("restart", interval=5000)]
        watcher = subprocess.Popen([sys.executable, "-I", str(WATCHER), cli], cwd=work, stdout=subprocess.PIPE)
        try:
            import select
            require(select.select([watcher.stdout], [], [], HOLD)[0], "no wake hint")
            require(f"pending {armed[0][0]} until {armed[0][1]}" in watcher.stdout.readline().decode(), "wrong wake")
        finally:
            watcher.kill()
            watcher.wait(timeout=5)
        time.sleep(max(0, (armed[0][1] - now_ms()) / 1000))
        watchers = [probe.watcher(), probe.watcher()]
        try:
            probe.await_done(armed, watchers)
            added = [probe.arm("new", interval=2500) for _ in range(4)]
            probe.await_done(added, watchers)
            probe.verify_final(*armed[0], "post restart")
        finally:
            for w in watchers:
                w.terminate()
            for w in watchers:
                require(w.wait(timeout=10) == 143, "shutdown")
        print("PASS SIGKILL, two supervisors, overdue and newly added timers")


if __name__ == "__main__":
    main(str(Path(sys.argv[1]).resolve()))
