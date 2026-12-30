"""Linux acceptance harness. The run directory contains only declarative inputs."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index_control import prepare


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prove(root, cli):
    repo, _ = prepare(root)
    git = "/usr/bin/git"
    pin = subprocess.check_output([cli, "snapshot-id", repo, git], timeout=30).decode().strip()
    package = root / "package"
    package.mkdir()
    for name in ("check_plan.alula.md", "registry.md"):
        shutil.copyfile(Path(__file__).resolve().parents[1] / "check_plan" / name, package / name)
    grants = {}
    checks = []
    for name, argv in [("head", ["diff", "--check", "HEAD"]), ("index", ["diff", "--cached", "--check"])]:
        request = dict(program=git, folder=str(repo), argv=argv, stdin="")
        grants[name] = dict(request, lifetime="foreground", program_sha256=sha(Path(git).read_bytes()),
                            snapshot_id=pin)
        checks.append({"$record": "Check", "fields": dict(request, grant=name, name=name)})
    data = json.dumps(dict(plan_id="git", fingerprint=sha(json.dumps(checks).encode()), checks=checks)).encode()
    manifest = json.dumps(dict(version=1, grants=grants, plan=dict(field="checks", input_sha256=sha(data)))).encode()
    (package / "input.json").write_bytes(data)
    (package / "grant.json").write_bytes(manifest)
    (package / "executor.toml").write_text(
        f'authority = "{package}"\ngrant_sha256 = "{sha(manifest)}"\n'
        'timeout_ms = 30000\nstdout_limit = 65536\nstderr_limit = 65536\n')

    def run(*args, expected):
        trace = root / "trace"
        result = subprocess.run(["strace", "-f", "-qq", "-s", "4096", "-e", "trace=execve,execveat",
                                 "-o", trace, cli, *args], cwd=package, capture_output=True, timeout=90)
        assert result.returncode == 0, (args, result.stderr)
        lines = trace.read_text().splitlines()
        calls = [line for line in lines if re.search(r'\bexecve(at)?\(', line)]
        assert len(calls) == 1 + len(expected), calls
        assert f'execve("{cli}",' in calls[0], calls
        for line, name in zip(calls[1:], expected):
            argv = json.dumps([git, *grants[name]["argv"]])
            assert f'execve("{git}", {argv},' in line and line.endswith("= 0"), line
        return result.stdout

    run("prepare", "check_plan.alula.md", "--id", "check-1", "--registry", "registry.md",
        "--config", "executor.toml", "--input", "input.json", expected=[])
    answer = run("resume", "check-1", expected=["head", "index"])
    assert answer.splitlines()[1] == b"finished Passed", answer
    fields = json.loads(answer.splitlines()[2])["fields"]
    assert fields["total"] == len(fields["results"]) == 2
    for ordinal, item in enumerate(fields["results"], 1):
        row = item["fields"]
        assert row["ordinal"] == ordinal and row["grant"] == checks[ordinal-1]["fields"]["grant"]
        assert row["outcome"]["name"] == "Completed" and row["outcome"]["fields"]["code"] == 0
    assert run("resume", "check-1", expected=[]) == answer
    print("PASS declarative package, direct Git calls 0/2/0, identical receipt")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        prove(Path(tmp), Path(sys.argv[1]).resolve(strict=True))
