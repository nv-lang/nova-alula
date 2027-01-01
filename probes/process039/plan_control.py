"""A later invalid command must prevent even the first launch."""
import hashlib
import json
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index_control import prepare


def sha(data):
    return hashlib.sha256(data).hexdigest()


def proof(root, cli):
    source = Path(__file__).resolve().parents[1] / "check_plan"
    repo, _ = prepare(root)
    binary = "/usr/bin/tee"
    if Path(binary).is_symlink():
        # Pin a regular file while retaining argv[0] for multicall coreutils.
        binary = shutil.copy(binary, str(root / "tee"))
    marker = root / "runs"
    snap = subprocess.check_output([cli, "snapshot-id", repo, binary], timeout=30).decode().strip()
    request = dict(program=binary, argv=["-a", str(marker)], folder=str(repo), stdin="x")
    grant = dict(request, lifetime="foreground", program_sha256=sha(Path(binary).read_bytes()),
                 snapshot_id=snap)
    check = dict(request, name="record", grant="record")
    start = [cli, "start", source / "check_plan.alula.md", "--registry", source / "registry.md",
             "--config", "executor.toml", "--input", "input.json"]

    def run(last, drift=False):
        checks = [{"$record": "Check", "fields": fields} for fields in (check, check, last)]
        data = json.dumps(dict(plan_id="batch", fingerprint=sha(json.dumps(checks).encode()),
                               checks=checks)).encode()
        manifest = json.dumps(dict(version=1, grants=dict(record=grant),
                                   plan=dict(field="checks", input_sha256=sha(data)))).encode()
        (root / "input.json").write_bytes(data + (b" " if drift else b""))
        (root / "grant.json").write_bytes(manifest)
        (root / "executor.toml").write_text(
            f'authority = "{root}"\ngrant_sha256 = "{sha(manifest)}"\n'
            'timeout_ms = 30000\nstdout_limit = 65536\nstderr_limit = 65536\n')
        return subprocess.run(start, cwd=root, capture_output=True, timeout=90)

    for changed in (dict(grant="other"), dict(argv=[]), dict(program="/usr/bin/true"),
                    dict(stdin="other"), dict(folder=str(root))):
        p = run(dict(check, **changed))
        assert p.returncode == 1 and b"plan check 3 outside grant" in p.stderr, p
        assert not marker.exists()
    p = run(check, True)
    assert p.returncode == 1 and b"plan input changed" in p.stderr and not marker.exists(), p
    p = run(check)
    assert p.returncode == 0 and marker.read_bytes() == b"xxx", p
    result = json.loads(p.stdout.splitlines()[2])
    assert result["$record"] == "PlanResult"
    fields = result["fields"]
    assert fields["total"] == 3 and fields["plan_id"] == "batch"
    assert fields["fingerprint"] == json.loads((root / "input.json").read_bytes())["fingerprint"]
    assert len(fields["results"]) == 3
    for ordinal, item in enumerate(fields["results"], 1):
        row = item["fields"]
        assert row["ordinal"] == ordinal and row["grant"] == "record"
        assert row["outcome"]["name"] == "Completed"
        assert row["outcome"]["fields"] == dict(code=0, stdout_hex="78", stderr_hex="",
            stdout_total=1, stderr_total=0, stdout_truncated=False, stderr_truncated=False)
    replay = subprocess.run([cli, "resume", p.stdout.split()[1]], cwd=root,
                            capture_output=True, timeout=60)
    assert replay.returncode == 0 and replay.stdout == p.stdout and marker.read_bytes() == b"xxx"
    print("PASS invalid tail and changed pin launch zero commands, repeated positions 3, replay 0")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        proof(Path(tmp), Path(sys.argv[1]).resolve(strict=True))
