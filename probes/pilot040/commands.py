"""Replay the frozen Nova invocations individually. This probe is not a batch owner."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targeted import SLOT_SHA, NOVA_SHA, GIT_ENV, LIMITS, launches


def digest(data):
    return sha256(data).hexdigest()


def capacity(root):
    mem = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines()
                   if line.startswith("MemAvailable:"))) * 1024
    assert mem >= 8 * 2**30 and shutil.disk_usage(root).free >= 5 * 2**30, "resource floor"


def verify(cli, reference, repo, root):
    assert digest((reference / "identity").read_bytes()) == "f09dccf4609c67f022208f387737ebc9620683942e261e4e0acdd33c864e8dea"
    commands = [(reference / f"{i}.command").read_bytes() for i in range(1, 15)]
    assert digest(b"".join(commands)) == "29be05800ac8b4e3930164992b39965ca7dcb489c5ec175b3ac7de0d38d957e5"
    assert all(c.count(b"\n") == 1 and c.endswith(b"\n") for c in commands)
    root.mkdir(mode=0o700)
    home = root / "home"
    home.mkdir(mode=0o700)
    cli_sha = digest(cli.read_bytes())
    print("CLI", cli_sha, flush=True)
    for i, raw in enumerate(commands, 1):
        if i in (1, 3):
            continue  # These require the original Git checkout, never the projection.
        words = raw.decode().rstrip("\n").split("\t")
        slot, targeted, nova = words[:3]
        assert targeted == "--targeted" and words[3] == "test"
        def pins():
            assert digest(Path(slot).read_bytes()) == SLOT_SHA
            assert digest(Path(nova).read_bytes()) == NOVA_SHA
            assert digest(cli.read_bytes()) == cli_sha
            def git(*args):
                return subprocess.run(["/usr/bin/git", *args], cwd=repo, env=GIT_ENV, check=True,
                                      capture_output=True, timeout=60).stdout
            assert git("rev-parse", "HEAD^{tree}") == b"9588de0f6c8516ad792b1c29015207541c6109a1\n"
            assert not git("status", "--porcelain", "--untracked-files=all")
        pins()
        name = f"check{i}"
        case = root / name
        case.mkdir()
        package = case / "packed"
        grant = dict(program=slot, argv=words[1:], stdin="", env={"set": dict(PATH="/usr/bin:/bin", NOVA_HOME=str(home))})
        profile = dict(version=2, folder=str(repo), plan_id=name, grants={name: grant}, checks=[name], limits=LIMITS)
        (case / "owner.json").write_text(json.dumps(profile))

        def run(label, *args):
            capacity(root)
            trace = case / label
            p = subprocess.run(["strace", "-f", "-qq", "-s", "4096", "-e", "signal=none",
                                "-e", "trace=execve,execveat", "-o", trace, cli, *args],
                               cwd=case if label == "pack" else package,
                               env=GIT_ENV, capture_output=True, timeout=4200)
            trace.with_suffix(".out").write_bytes(p.stdout)
            trace.with_suffix(".err").write_bytes(p.stderr)
            assert p.returncode == 0, (i, label, p.returncode, p.stderr[:300])
            calls = launches(trace)
            assert calls[0][0] == str(cli) and calls[0][2] == 0
            if label == "first":
                for program, argv in [(slot, words), (nova, words[2:])]:
                    assert [(json.loads(a), rc) for f, a, rc, _ in calls if f == program] == [(argv, 0)]
            else:
                assert len(calls) == 1
            return p.stdout

        print("BEGIN", i, words[4:], flush=True)
        run("pack", "pack-checks", case / "owner.json", package)
        run("prepare", "prepare", "check_plan.alula.md", "--id", name, "--registry", "registry.md",
            "--config", "executor.toml", "--input", "input.json")
        pins()
        first = run("first", "resume", name)
        lines = first.splitlines()
        assert lines[1] == b"finished Passed"
        report = json.loads(lines[2])["fields"]
        assert report["plan_id"] == name and len(report["results"]) == report["total"] == 1
        result = report["results"][0]["fields"]["outcome"]["fields"]
        assert result["code"] == 0
        inst = package / ".alula" / name
        journal = inst / "inst.journal"
        recorded = journal.read_bytes()
        assert recorded.count(b"admit process-") == recorded.count(b"done process-1 exit1 ") == 1
        refs = ["0"]
        for stream in ("stdout", "stderr"):
            data = (inst / f"inst.process-1.{stream}.v1").read_bytes()
            assert not result[stream + "_truncated"] and len(data) == result[stream + "_total"]
            assert data.hex() == result[stream + "_hex"]
            refs.extend([str(len(data)), str(len(data)), digest(data)])
            if stream == "stdout":
                assert data.splitlines()[-1] == b"PASS: 1  FAIL: 0" and data.startswith(b"PASS ")
        assert ("done process-1 exit1 " + ":".join(refs)).encode() in recorded.splitlines()
        assert run("repeat", "resume", name) == first
        assert journal.read_bytes() == recorded
        pins()
        print("PASS", i, "admit=1 slot=1 nova=1 replay=0", flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        sys.exit("python3 -IB commands.py CLI CHECK_DIR PROJECTION NEW_EVIDENCE_DIRECTORY")
    verify(*(Path(p).resolve() for p in sys.argv[1:]))
