"""Opt-in Linux check inside an owner BB session. Read only the current thread."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(value, message):
    if not value:
        raise SystemExit(message)


def main(binary, executable, cli_pin, program_pin):
    cli, program = (Path(arg).resolve(strict=True) for arg in (binary, executable))
    require(sha(cli.read_bytes()) == cli_pin and sha(program.read_bytes()) == program_pin,
            "unexpected executable")
    reviewer = os.environ["BB_THREAD_ID"]
    require(reviewer.startswith("thr_") and reviewer[4:].isalnum(), "invalid thread")
    here = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        repo = root / "repo"

        def run(*args):
            result = subprocess.run(args, cwd=root, capture_output=True, timeout=90)
            require(result.returncode == 0, f"{Path(args[0]).name} {args[1]} exit {result.returncode}")
            return result.stdout

        run("git", "init", "-q", repo)
        run("git", "-C", repo, "-c", "user.name=probe", "-c", "user.email=test@example.org",
            "commit", "-qm", "base", "--allow-empty")
        snapshot = run(cli, "snapshot-id", repo, program).decode().strip()
        names = [name for name in ("PATH", "BB_THREAD_ID", "BB_SERVER_URL", "BB_DATA_DIR",
                                   "BB_HOST_DAEMON_PORT", "BB_THREAD_TOKEN") if name in os.environ]
        grant = dict(program=str(program), folder=str(repo), lifetime="foreground", stdin="",
                     argv=["thread", "log", reviewer, "--all", "--json"],
                     program_sha256=program_pin, snapshot_id=snapshot,
                     env={"inherit": names})
        data = json.dumps(dict(version=1, grants={"log": grant})).encode()
        (root / "grant.json").write_bytes(data)
        (root / "executor.toml").write_text(
            f'authority = "{root}"\ngrant_sha256 = "{sha(data)}"\n'
            'timeout_ms = 30000\nstdout_limit = 65536\nstderr_limit = 1024\n')
        (root / "input.json").write_text(json.dumps(dict(program=str(program), folder=str(repo),
                                                         reviewer=reviewer)))
        answer = run(cli, "start", here / "thread-log.alula.md", "--registry",
                     here / "process-registry.md", "--config", "executor.toml", "--input", "input.json")
        header, state, body = answer.decode().splitlines()
        require(state == "finished Done" and header.startswith("instance "), "unconfirmed log")
        instance = header.split()[1]
        events = json.loads(bytes.fromhex(body))
        require(isinstance(events, list) and events and all(e["threadId"] == reviewer for e in events),
                "foreign or missing event")
        require(events[0]["seq"] == 1 and all(a["seq"] < b["seq"] for a, b in zip(events, events[1:])),
                "unexpected event sequence")
        journal = root / ".alula" / instance / "inst.journal"
        before = journal.read_bytes()
        require(before.count(b"admit process-") == before.count(b"done process-") == 1, "wrong call count")
        for _ in range(2):
            require(run(cli, "resume", instance) == answer and journal.read_bytes() == before, "replay changed")
        require(sha(cli.read_bytes()) == cli_pin and sha(program.read_bytes()) == program_pin,
                "executable changed")
        print("PASS live thread read", len(events), "events, two stable resumes", sha(cli.read_bytes()))


if __name__ == "__main__":
    main(*sys.argv[1:])
