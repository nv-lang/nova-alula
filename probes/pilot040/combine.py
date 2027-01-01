"""Independent check of the check-combined CLI on a disposable Linux repo."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(top):
    return {str(p.relative_to(top)): (None if p.is_dir() else p.read_bytes())
            for p in top.rglob("*")}


def verify(cli, root):
    repo = root / "repo"
    repo.mkdir()
    scratch = root / "scratch"
    scratch.mkdir(mode=0o700)
    folder = root / "dir"
    folder.mkdir()
    git = "/usr/bin/git"
    pin = sha(Path(git).read_bytes())
    env = dict(PATH="/usr/bin:/bin", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")

    def run(*args, cwd=repo, check=True):
        return subprocess.run([git, *args], cwd=cwd, check=check, timeout=20, env=env,
                              capture_output=True).stdout

    def content(*edits):
        files = dict(base_files)
        for edit in edits:
            files.update(edit)
        return files

    def reset_files(*edits):
        for name in base_files:
            (repo / name).unlink(missing_ok=True)
        for name, data in content(*edits).items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_bytes(data)

    # Expected trees come from explicit final bytes in a separate repository, not from patches.
    def tree_of(files):
        place = Path(tempfile.mkdtemp(dir=root))
        try:
            for name, data in files.items():
                (place / name).parent.mkdir(parents=True, exist_ok=True)
                (place / name).write_bytes(data)
            run("init", "-q", cwd=place)
            run("add", "-A", cwd=place)
            return run("write-tree", cwd=place).decode().strip()
        finally:
            shutil.rmtree(place)

    shared = b"l1\nl2\nl3\nl4\nl5\nl6\nl7\nl8\nl9\n"
    base_files = {"a/one.txt": b"one\n", "a/two.txt": b"two\n", "sub/deep/file.txt": b"deep\n",
                  "shared.txt": shared, "bin.dat": bytes(range(256)) * 4 + b"\n"}
    reset_files()
    run("init", "-q")
    run("add", ".")
    run("-c", "user.name=Test", "-c", "user.email=t@example.org", "commit", "-qm", "base")
    base = run("rev-parse", "HEAD").decode().strip()
    assert run("status", "--porcelain") == b""

    changes = [
        ("alice", {"a/one.txt": b"one\nfirst\n"}),
        ("bob", {"a/two.txt": b"two\nsecond\n", "bin.dat": b"\x00\x01bin\n" * 40}),
        ("alice", {"shared.txt": shared.replace(b"l1\n", b"L1\n")}),
        ("carol", {"shared.txt": shared.replace(b"l9\n", b"L9\n")}),
    ]
    patches, paths, trees = [], [], []
    for author, edit in changes:
        reset_files(edit)
        patches.append(run("diff", "--binary"))
        paths.append(run("diff", "--name-only").decode().split("\n")[:-1])
        trees.append(tree_of(content(edit)))
        reset_files()
    assert paths[2] == paths[3] == ["shared.txt"]

    # Keep an unrelated change staged. Even a successful check must leave it alone.
    (repo / "unrelated.txt").write_text("local\n")
    run("add", "unrelated.txt")

    def manifest(items, raw=None):
        if raw is None:
            raw = json.dumps({"version": 1, "items": items}, indent=1).encode() + b"\n"
        folder.mkdir(exist_ok=True)
        (folder / "manifest.json").write_bytes(raw)
        return sha(raw)

    def item(index, **change):
        record = dict(author=changes[index][0], tree=trees[index], sha256=sha(patches[index]),
                      paths=paths[index])
        record.update(change)
        return record

    def release(indexes):
        for stale in folder.glob("*.patch"):
            stale.unlink()
        for number, index in enumerate(indexes):
            (folder / f"{number}.patch").write_bytes(patches[index])
        return manifest([item(index) for index in indexes])

    refusals = 0

    def check(digest, base_id=base, program=pin, passed=False, folder=folder):
        nonlocal refusals
        before = (snapshot(repo), snapshot(folder), snapshot(scratch))
        p = subprocess.run([cli, "check-combined", repo, scratch, base_id, program, folder, digest],
                           capture_output=True, timeout=90)
        assert (snapshot(repo), snapshot(folder), snapshot(scratch)) == before
        assert not list(scratch.iterdir())
        if not passed:
            refusals += 1
            assert p.returncode == 1 and not p.stdout, (p.returncode, p.stdout, p.stderr)
            return
        assert p.returncode == 0, p.stderr
        assert p.stdout.count(b"\n") == 1 and p.stdout.endswith(b"\n")
        tree, out = p.stdout.decode().split()
        assert out == digest
        return tree

    disjoint = tree_of(content(changes[0][1], changes[1][1]))
    digest = release([0, 1])
    assert check(digest, passed=True) == disjoint
    assert check(digest, passed=True) == disjoint
    assert check(release([0]), passed=True) == trees[0]
    assert check(release([1, 0]), passed=True) == disjoint
    # Different hunks still share one reservation.
    check(release([2, 3]))
    check(release([0, 2, 1, 3]))
    check(release([0, 0]))
    check(release([]))
    digest = release([0, 1])
    raw = (folder / "manifest.json").read_bytes()
    (folder / "manifest.json").write_bytes(raw + b" ")
    check(digest)
    manifest([item(0), item(1, author="mallory")])
    check(digest)
    for change in (dict(tree="0"*40), dict(sha256="0"*64), dict(author=""),
                   dict(paths=paths[1]+["a/one.txt"]), dict(paths=["a/two.txt"]),
                   dict(paths=paths[1]+["a/one.txt/sub"]), dict(surprise=True)):
        check(manifest([item(0), item(1, **change)]))
    for version in (2, "1", True, 1.5):
        check(manifest([], json.dumps(dict(version=version, items=[item(0),item(1)])).encode()))
    check(manifest([], raw.replace(b'"version": 1', b'"version": 1, "version": 1')))

    # Patch substitution behind a digest that matches the substituted bytes.
    digest = release([0, 1])
    swapped = patches[0].replace(b"first\n", b"First\n")
    assert swapped != patches[0] and len(swapped) == len(patches[0])
    (folder / "0.patch").write_bytes(swapped)
    check(manifest([item(0, sha256=sha(swapped)), item(1)]))
    (folder / "0.patch").write_bytes(patches[0] + b"\n")
    check(digest)
    (folder / "0.patch").write_bytes(patches[1])
    check(manifest([item(0, sha256=sha(patches[1])), item(1)]))
    (folder / "0.patch").write_bytes(b"")
    check(manifest([item(0, sha256=sha(b"")), item(1)]))
    (folder / "0.patch").unlink()
    check(digest)
    (folder / "2.patch").write_bytes(patches[2])
    check(digest)
    (folder / "2.patch").unlink()

    digest = release([0, 1])
    check(digest, program="0" * 64)
    check(digest, base_id="0" * 40)
    check(digest, base_id=base[:39])
    run("reset", "-q", "--hard", "HEAD")
    run("checkout", "-q", "-b", "drift")
    reset_files(changes[0][1])
    run("add", "-A")
    run("-c", "user.name=Test", "-c", "user.email=t@example.org", "commit", "-qm", "drift")
    reset_files()
    check(digest)
    print(f"PASS combined trees, repeat, order, overlapping paths, {refusals} refusals, unchanged checkout, index and objects")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        sys.exit("python3 -IB combine.py CLI")
    with tempfile.TemporaryDirectory() as work:
        verify(Path(sys.argv[1]).resolve(strict=True), Path(work))
