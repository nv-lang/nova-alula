"""Direct Process invocation with an isolated BB double. Never call live BB."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


here = Path(__file__).resolve().parent
cli = Path(sys.argv[1]).resolve(strict=True)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    repo = root / "repo"
    repo.mkdir()
    env = dict(PATH="/usr/bin:/bin", HOME=tmp, GIT_CONFIG_NOSYSTEM="1",
               BB_SERVER_URL="fixture", UNRELATED="hidden")

    def run(*args, expected=0):
        p = subprocess.run(args, cwd=root, env=env, capture_output=True, timeout=60)
        assert p.returncode == expected, (p.returncode, p.stdout[:160], p.stderr[:300])
        return p.stdout

    run("git", "init", "-q", repo)
    (repo / "tracked").write_text("fixture")
    run("git", "-C", repo, "add", "tracked")
    run("git", "-C", repo, "-c", "user.name=test", "-c", "user.email=t@example.org",
        "commit", "-qm", "base")
    program = root / "bb"
    program.write_text('''#!/usr/bin/python3 -I
import os, sys
from pathlib import Path
with Path("../calls").open("a") as f:
    f.write("call\\n")
assert sys.argv[1:] == ["thread", "log", "thr_r", "--all", "--json"]
assert os.getenv("BB_SERVER_URL") == "fixture" and "UNRELATED" not in os.environ
mode = os.environ["MODE"]
print("x"*8192 if mode == "long" else '[{"seq":1}]')
if mode == "noisy": print("x"*8192, file=sys.stderr)
sys.exit(int(mode == "error"))
''')
    program.chmod(0o700)
    snapshot = run(cli, "snapshot-id", repo, program).decode().strip()
    calls = root / "calls"

    def launch(mode, reviewer="thr_r", expected=0):
        grant = dict(program=str(program), folder=str(repo), lifetime="foreground", stdin="",
                     argv=["thread", "log", "thr_r", "--all", "--json"],
                     program_sha256=sha(program.read_bytes()), snapshot_id=snapshot,
                     env={"inherit": ["BB_SERVER_URL"], "set": {"MODE": mode}})
        data = json.dumps(dict(version=1, grants={"log": grant})).encode()
        (root / "grant.json").write_bytes(data)
        (root / "executor.toml").write_text(
            f'authority = "{root}"\ngrant_sha256 = "{sha(data)}"\n'
            'timeout_ms = 5000\nstdout_limit = 4096\nstderr_limit = 1024\n')
        (root / "input.json").write_text(json.dumps(dict(program=str(program), folder=str(repo),
                                                          reviewer=reviewer)))
        return run(cli, "start", here / "thread-log.alula.md", "--registry",
                   here.parent / "process039/registry.md", "--config", "executor.toml",
                   "--input", "input.json", expected=expected)

    answer = launch("ok")
    assert answer.splitlines()[1:] == [b"finished Done", b'[{"seq":1}]\n'.hex().encode()], answer
    assert run(cli, "resume", answer.split()[1]) == answer
    for wrong in ("thr_other", "--self", "thr_r; true"):
        launch("ok", wrong, 1)
    assert calls.read_text() == "call\n"
    for mode in ("error", "long", "noisy"):
        launch(mode, expected=1)
    assert calls.read_text() == "call\n" * 4
    print("PASS exact argv, isolated environment, replay, three foreign IDs, exit and both truncations")
