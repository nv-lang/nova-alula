"""Verify publication from the outside, including races and raw Git bytes."""
import concurrent.futures
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index_control import prepare, inventory


def check(cli, root):
    repo, altered = prepare(root)
    program = "/usr/bin/git"
    dest = root / "isolated"

    def identity(folder):
        return subprocess.check_output(
            [cli, "snapshot-id", folder, program], timeout=60).decode().strip()

    def publish(path):
        return subprocess.run([cli, "snapshot-copy", repo, path, program, pin],
                              timeout=90, capture_output=True)

    # Keep HEAD clean and a different staged version in the published tree.
    (repo / ".git/index").write_bytes(altered)
    (repo / "untracked").write_bytes(b"\0\xff")
    (repo / "untracked").chmod(0o751)
    frozen = inventory(repo)
    pin = identity(repo)
    (repo / "a").write_bytes(b"changed")
    assert publish(dest).returncode == 1 and not dest.exists()
    (repo / "a").write_bytes(b"clean\n")
    assert identity(repo) == pin
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        results = list(pool.map(publish, [dest, dest]))
    assert sorted(p.returncode for p in results) == [0, 1], results
    published = next(p.stdout.decode().strip() for p in results if not p.returncode)
    assert dest.stat().st_mode & 0o7777 == 0o700
    assert identity(dest) == published != pin
    assert inventory(dest) == frozen == inventory(repo)
    for path in frozen:
        assert not os.path.samefile(repo / path, dest / path), path
    (repo / "a").write_bytes(b"changed")
    assert inventory(dest) == frozen and identity(dest) == published
    for args, expected in [(["--check", "HEAD"], 0), (["--cached", "--check"], 2)]:
        result = subprocess.run([program, "diff", *args], cwd=dest,
                                capture_output=True, timeout=30)
        assert result.returncode == expected, result
    assert identity(dest) == published
    (repo / "a").write_bytes(b"clean\n")
    (dest / "a").write_bytes(b"keep")
    assert publish(dest).returncode == 1 and (dest / "a").read_bytes() == b"keep"
    assert publish(repo / "nested").returncode == 1
    assert inventory(repo) == frozen and set(root.iterdir()) == {repo, dest}
    print("PASS stale source, exclusive publication, staged bytes, modes, independence, no replacement")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]).resolve(strict=True), Path(tmp))
