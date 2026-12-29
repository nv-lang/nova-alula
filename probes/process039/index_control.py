"""Independent Linux fixture for index-only changes in a sealed checkout."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile


def git(repo, *args, expected=0):
    p = subprocess.run(["/usr/bin/git", *args], cwd=repo, capture_output=True,
                       env={"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1",
                            "GIT_CONFIG_GLOBAL": "/dev/null", "LC_ALL": "C"},
                       timeout=15)
    assert p.returncode == expected, (args, p.returncode, p.stderr)
    return p.stdout


def prepare(root):
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "a").write_bytes(b"clean\n")
    git(repo, "add", "a")
    git(repo, "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
        "commit", "-qm", "base")
    # Generate the altered index and its referenced blob before sealing.
    # Restore the original index, leaving the blob in the object database.
    index = repo / ".git/index"
    clean = index.read_bytes()
    (repo / "a").write_bytes(b"clean\nadded  \n")
    git(repo, "add", "a")
    altered = index.read_bytes()
    assert altered != clean
    (repo / "a").write_bytes(b"clean\n")
    index.write_bytes(clean)
    git(repo, "update-index", "--refresh")
    return repo, altered


def inventory(repo):
    return {p.relative_to(repo): (p.stat().st_mode, p.read_bytes())
            for p in repo.rglob("*") if p.is_file()}


def substitute(repo, altered):
    before = inventory(repo)
    (repo / ".git/index").write_bytes(altered)
    after = inventory(repo)
    assert before.keys() == after.keys()
    assert {k for k in before if before[k] != after[k]} == {Path(".git/index")}
    with tempfile.TemporaryDirectory() as tmp:
        control = shutil.copytree(repo, Path(tmp) / "control")
        assert git(control, "diff", "--check", "HEAD") == b""
        assert b"trailing whitespace" in git(control, "diff", "--cached", "--check", expected=2)
    assert after == inventory(repo)


def proof(cli, root):
    repo, altered = prepare(root)
    original = inventory(repo)
    program = "/usr/bin/git"
    identity = [cli, "snapshot-id", repo, program]
    pin = subprocess.check_output(identity, timeout=30).strip().decode("ascii")
    assert len(pin) == 64 and bytes.fromhex(pin).hex() == pin
    assert original == inventory(repo)
    other = shutil.copytree(repo, root / "mutation-control")
    control_id = [cli, "snapshot-id", other, program]
    control_pin = subprocess.check_output(control_id, timeout=30)
    blob = next(p for p in (other / ".git/objects").glob("??/*") if p.is_file())
    for path in (other / "a", other / ".git/config", blob):
        backup = root / "backup"
        path.rename(backup)
        try:
            path.write_bytes(backup.read_bytes() + b"\n")
            path.chmod(backup.stat().st_mode)
            fresh = subprocess.run(control_id, capture_output=True, timeout=30)
            assert fresh.returncode == 1 or (fresh.returncode == 0 and
                                             fresh.stdout != control_pin), path
        finally:
            backup.replace(path)
    assert subprocess.check_output(control_id, timeout=30) == control_pin
    source = Path(__file__).resolve().parents[1] / "process036"
    for name in ("process.alula.md", "registry.md"):
        data = (source / name).read_text(encoding="utf-8")
        data = data.replace("RunIt { program str", "RunIt { grant str, program str")
        data = data.replace("| program | str |", "| grant | str | exact operation |\n| program | str |")
        data = data.replace("RunIt { program: input.", "RunIt { grant: input.grant, program: input.")
        (root / name).write_text(data, encoding="utf-8")
    spec = dict(program=program, folder=str(repo), stdin="", argv=["diff", "--check", "HEAD"])
    entry = dict(spec, lifetime="foreground", env={"set": {"GIT_OPTIONAL_LOCKS": "0"}},
                 program_sha256=hashlib.sha256(Path(program).read_bytes()).hexdigest(),
                 snapshot_id=pin)
    manifest = json.dumps({"version": 1, "grants": {
        "head": entry, "cached": dict(entry, argv=["diff", "--cached", "--check"],
                                     env={"set": {"LC_ALL": "C", "GIT_OPTIONAL_LOCKS": "0"}})}}).encode()
    (root / "grant.json").write_bytes(manifest)
    (root / "executor.toml").write_text(
        f'authority = "{root}"\ngrant_sha256 = "{hashlib.sha256(manifest).hexdigest()}"\n'
        'timeout_ms = 10000\nstdout_limit = 65536\nstderr_limit = 65536\n')
    (root / "input.json").write_text(json.dumps(dict(spec, grant="head")))
    args = ["start", "process.alula.md", "--registry", "registry.md", "--config",
            "executor.toml", "--input", "input.json"]

    def run(words, calls):
        trace = root / "trace"
        result = subprocess.run(["strace", "-f", "-qq", "-e", "trace=execve,execveat",
                                 "-o", trace, cli, *words], cwd=root, capture_output=True, timeout=40)
        launches = [line for line in trace.read_bytes().splitlines() if b'"/usr/bin/git"' in line]
        assert len(launches) == calls, (len(launches), calls, result.returncode, result.stderr)
        return result

    first = run(args, 1)
    assert first.returncode == 0 and b"finished Done" in first.stdout, first.stderr
    assert original == inventory(repo), [k for k in original if original[k] != inventory(repo).get(k)]
    key = first.stdout.split()[1].decode()
    repeated = run(["resume", key], 0)
    assert repeated.returncode == 0 and repeated.stdout == first.stdout
    for grant in ("cached", "absent"):
        (root / "input.json").write_text(json.dumps(dict(spec, grant=grant)))
        assert run(args, 0).returncode == 1
    (root / "input.json").write_text(json.dumps(dict(spec, grant="cached",
                                                     argv=["diff", "--cached", "--check"])))
    cached = run(args, 1)
    assert cached.returncode == 0 and b"finished Done" in cached.stdout, cached.stderr
    (root / "input.json").write_text(json.dumps(dict(spec, grant="head")))
    pending = run(["prepare", args[1], "--id", "before-change", *args[2:]], 0)
    assert pending.returncode == 0, pending.stderr
    assert original == inventory(repo)
    substitute(repo, altered)
    assert subprocess.check_output(identity, timeout=30).strip().decode() != pin
    assert run(args, 0).returncode in (1, 2)
    assert run(["resume", "before-change"], 0).returncode == 1
    print("PASS both exact grants, replay 0, wrong selection 0, index drift before start/resume 0")


if __name__ == "__main__" and len(sys.argv) == 2:
    with tempfile.TemporaryDirectory() as tmp:
        proof(Path(sys.argv[1]).resolve(strict=True), Path(tmp))
elif __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        substitute(*prepare(Path(tmp)))
    print("PASS only index differs, HEAD clean, cached diff rejected")
