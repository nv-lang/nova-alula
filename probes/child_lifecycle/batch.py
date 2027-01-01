"""Linux acceptance of the mandatory batch. No BB calls."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

if not __debug__:
    raise SystemExit("assertions required")

cli = Path(sys.argv[1]).resolve(strict=True)
here = Path(__file__).resolve().parent
ops = "spawn wait archive stop clean verify".split()
tickets = [c * 64 for c in "abc"]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def case(plan, required, fault=None, invalid=False):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        repo = root / "repo"
        exe = root / "double"
        exe.write_text("""#!/bin/sh
set -eu
d=${0%/*}
echo "$1:$2" >> "$d/trace"
if [ "$1:$2" = "$(cat "$d/fault")" ]; then
    printf '%s:wrong' "$1"
else
    printf '%s:%s' "$1" "$2"
fi
""")
        exe.chmod(0o700)
        (root / "trace").touch()
        (root / "fault").write_text(fault or "")

        def run(*cmd, rc=0):
            p = subprocess.run(cmd, cwd=root, capture_output=True, timeout=60)
            assert p.returncode == rc, (cmd, p.stdout, p.stderr)
            return p.stdout

        run("git", "init", "-q", repo)
        run("git", "-C", repo, "-c", "user.name=test", "-c", "user.email=t@example.org",
            "commit", "--allow-empty", "-qm", "base")
        pin = run(cli, "snapshot-id", repo, exe).decode().strip()
        common = dict(program=str(exe), folder=str(repo), lifetime="foreground", stdin="",
                      program_sha256=sha(exe.read_bytes()), snapshot_id=pin,
                      env={"set": {"PATH": "/usr/bin:/bin"}})
        grants = {op + str(i): dict(common, argv=[op, t])
                  for i, t in enumerate(plan or tickets[:1]) for op in ops}
        data = json.dumps(dict(version=1, grants=grants)).encode()
        (root / "grant.json").write_bytes(data)
        (root / "executor.toml").write_text(
            f'authority = "{tmp}"\ngrant_sha256 = "{sha(data)}"\n'
            'timeout_ms = 5000\nstdout_limit = 128\nstderr_limit = 128\n')
        inputs = dict(program=str(exe), folder=str(repo), tickets=plan, required=required)
        (root / "input.json").write_text(json.dumps(inputs))
        rc = 1 if invalid or fault else 0
        result = run(cli, "start", here / "child.alula.md", "--registry",
                     here.parent / "pilot040/process-registry.md", "--config", "executor.toml",
                     "--input", "input.json", rc=rc)
        assert result.splitlines()[1] == (b"finished Unknown" if rc else b"finished Closed"), result
        expected = []
        if not invalid:
            expected = ["spawn:" + t for t in plan]
            for t in plan:
                for op in ops[1:]:
                    if expected.count(fault) and fault.endswith(":" + t):
                        break
                    expected.append(op + ":" + t)
        instance = result.split()[1].decode()
        journal = root / ".alula" / instance / "inst.journal"
        before = journal.read_bytes() if journal.exists() else b""
        assert before.count(b"admit process-") == before.count(b"done process-") == len(expected)
        for _ in range(2):
            assert run(cli, "resume", instance, rc=rc) == result
            assert (journal.read_bytes() if journal.exists() else b"") == before
            assert (root / "trace").read_text().splitlines() == expected
        print("PASS", required, len(expected), fault or "-")


if __name__ == "__main__":
    for n in (3, 2, 1):
        case(tickets[:n], n)
    for op in ops:
        case(tickets, 3, op + ":" + tickets[1])
    for plan, n in [([], 0), (tickets[:2], 3), (tickets + ["d"*64], 4),
                    (tickets[:2] + tickets[:1], 3), (tickets[:2] + tickets[1:2], 3),
                    (tickets[:1]*2, 2), ([""], 1)]:
        case(plan, n, invalid=True)
