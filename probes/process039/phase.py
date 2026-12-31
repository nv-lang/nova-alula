"""Linux acceptance for process-status. The local double never contacts services."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index_control import prepare, inventory

# A small test-only executable keeps the preflight fast. The durable marker
# precedes the wait. The lost-response child exits on its own after two seconds.
DOUBLE = r"""
#include <fcntl.h>
#include <unistd.h>
int main(int argc, char **argv) {
    if (argc != 3) return 7;
    int fd = open(argv[2], O_CREAT|O_APPEND|O_WRONLY, 0600);
    if (fd < 0 || write(fd, "x", 1) != 1 || fsync(fd) || close(fd)) return 8;
    if (argv[1][0] == 's') sleep(45);
    if (argv[1][0] == 'l') sleep(2);
    return 124;
}
"""


def state(folder):
    """Mode, timestamps and bytes of every file below `folder`: what a read-only
    observer must leave untouched (access time excluded)."""
    return {p.relative_to(folder): (p.stat().st_mode, p.stat().st_mtime_ns,
                                    p.stat().st_ctime_ns, p.read_bytes())
            for p in folder.rglob("*") if p.is_file()}


def check(root, cli):
    repo, _ = prepare(root)
    original = inventory(repo)
    exe = root / "double"
    subprocess.run(["cc", "-x", "c", "-", "-o", exe], input=DOUBLE.encode(),
                   check=True, timeout=30)
    marker = root / "private-marker"
    trace = root / "trace"

    def run(cwd, words, expected=()):
        p = subprocess.run(["strace", "-f", "-qq", "-e", "trace=execve,execveat",
                            "-o", trace, cli, *words], cwd=cwd, capture_output=True, timeout=180)
        paths = []
        for line in trace.read_text().splitlines():
            if not re.search(r"execve(at)?\(", line):
                continue
            match = re.match(r'\d+\s+execve\("([^"]+)",', line)
            assert match, line
            paths.append(match[1])
        assert paths == [str(cli), *map(str, expected)], (paths, p.stderr)
        return p

    def pack(name, timeout):
        target = root / name
        grant = dict(program=str(exe), argv=[name, str(marker)], stdin="")
        owner = dict(version=2, folder=str(repo), grants={"one": grant},
                     plan_id="verify", checks=["one", "one"],
                     limits=dict(timeout_ms=timeout, stdout_limit=128, stderr_limit=128))
        profile = root / "owner.json"
        profile.write_text(json.dumps(owner))
        p = run(root, ["pack-checks", profile, target])
        assert p.returncode == 0, p.stderr
        p = run(target, ["prepare", "check_plan.alula.md", "--id", "phase",
                         "--registry", "registry.md", "--config", "executor.toml", "--input", "input.json"])
        assert p.returncode == 0, p.stderr
        return target / ".alula" / "phase"

    def status(path, phase="unknown", reason="unknown", code=None, request="process-1"):
        before = state(path.parent.parent)
        a, b = [run(root, ["process-status", path, request, *args]) for args in ([], ["--json"])]
        assert a.returncode == b.returncode == (3 if phase == "unknown" else 0), (a.stdout, a.stderr)
        assert before == state(path.parent.parent) and (a.stdout, a.stderr) == (b.stdout, b.stderr)
        assert str(marker).encode() not in a.stdout + a.stderr
        report = json.loads(a.stdout)
        assert report["format"] == "alula-process-status-v1"
        assert report["instance"] == path.name and report["request"] == request
        assert (report["phase"], report["reason"], report["exit_code"]) == (phase, reason, code), report
        expected = {"before_start": "no", "unknown": "unknown"}.get(phase, "yes")
        assert report["started"] == expected
        assert report["termination"] == ("not_started" if expected == "no" else "unconfirmed")
        if phase != "unknown":
            due = next(s for s in (path / "inst.journal").read_text().splitlines() if s.startswith("due "))
            assert report["deadline_ms"] == int(due.split()[2]) and report["gap"] == ""

        return report

    for args in ([], [root, "process-0"], [root, "../process-1"], [root, "process-1", "--bogus"]):
        assert run(root, ["process-status", *args]).returncode == 2

    for name, timeout, phase, reason, code in [
        ("exit", 30000, "completed", "exit", 124),
        ("sleep", 3000, "running", "deadline", None),
        ("before", 1, "before_start", "deadline", None),
    ]:
        # Force nontrivial validation before handoff in the one-ms case.
        if name == "before":
            (repo / "validation").write_bytes(bytes(1048576))
        path = pack(name, timeout)
        marker.unlink(missing_ok=True)
        cmd = ["resume", "phase"]
        launched = [] if name == "before" else [exe]
        p = run(path.parent.parent, cmd, launched)
        assert p.returncode == (0 if code == 124 else 1), (p.stdout, p.stderr)
        status(path, phase, reason, code)
        status(path, request="process-9")
        replay = run(path.parent.parent, cmd)
        assert (replay.returncode, replay.stdout) == (p.returncode, p.stdout)
        status(path, phase, reason, code)
        assert (marker.read_bytes() if marker.exists() else b"") == b"x" * len(launched)
        journal = path / "inst.journal"
        raw = journal.read_bytes()
        assert raw.count(b"admit process-1\n") == 1 and b"process-2" not in raw
        broken = [raw[:-1], raw + b"bad\n"]
        if code is None:
            broken.append(raw.replace(b"due process-1 ", b"due process-1 9"))
        else:
            broken.append(raw.replace(b"exit1 124:", b"exit1 0:"))
        for bad in broken:
            journal.write_bytes(bad)
            status(path)
        journal.write_bytes(raw)
        for filename in ("inst.snapshot", "inst.events", "artifact", "inst.process-1.body"):
            source = path / filename
            data = source.read_bytes()
            source.write_bytes(data[:-1])
            status(path)
            source.write_bytes(data)
        if code is None:
            word = raw.split()[-1]
            assert re.fullmatch(rb"proc-(before|running)-deadline:[0-9a-f]{64}", word)
            journal.write_bytes(raw.replace(word, b"NoResult"))
            # The due date survives a legacy refusal, but does not prove its cause.
            legacy = status(path)
            assert legacy == status(path)
            due = next(s for s in raw.splitlines() if s.startswith(b"due "))
            assert legacy["deadline_ms"] == int(due.split()[2]) and legacy["gap"] == "", legacy
            assert journal.read_bytes() == raw.replace(word, b"NoResult")
            journal.write_bytes(raw.replace(word, word[:-1] + (b"0" if word[-1:] != b"0" else b"1")))
            status(path)
            journal.write_bytes(raw)
        renamed = path.with_name("another")
        path.rename(renamed)
        status(renamed)
        renamed.rename(path)
        if name == "before":
            (repo / "validation").unlink()
        print("PASS", name, phase, reason, flush=True)

    marker.unlink(missing_ok=True)
    path = pack("lost", 30000)
    with subprocess.Popen([cli, "resume", "phase"], cwd=path.parent.parent,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
        try:
            end = time.monotonic() + 60
            while not marker.exists() or marker.read_bytes() != b"x":
                assert child.poll() is None and time.monotonic() < end
                time.sleep(0.01)
        finally:
            child.kill()
            child.wait(timeout=10)
    assert b"done process-1" not in (path / "inst.journal").read_bytes()
    status(path)
    for _ in range(2):
        assert run(path.parent.parent, ["resume", "phase"]).returncode == 3
        status(path)
    assert marker.read_bytes() == b"x"
    assert (path / "inst.journal").read_bytes().count(b"admit process-1\n") == 1
    assert original == inventory(repo)
    print("PASS lost CLI after marker, no second handoff")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), Path(sys.argv[1]).resolve(strict=True))
