"""Check actual staged paths and object isolation on a disposable Linux repo."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify(cli, root):
    repo = root / "repo"
    repo.mkdir()
    scratch = root / "scratch"
    scratch.mkdir(mode=0o700)
    git = "/usr/bin/git"
    pin = sha(Path(git).read_bytes())

    def run(*args):
        return subprocess.run([git, *args], cwd=repo, check=True, timeout=20,
                              env=dict(PATH="/usr/bin:/bin", GIT_CONFIG_GLOBAL="/dev/null",
                                       GIT_CONFIG_NOSYSTEM="1"), capture_output=True).stdout

    run("init", "-q")
    (repo / "a").write_text("one\n")
    (repo / "b").write_text("two\n")
    run("add", ".")
    run("-c", "user.name=Test", "-c", "user.email=t@example.org", "commit", "-qm", "base")
    base = run("rev-parse", "HEAD").decode().strip()
    (repo / "a").write_text("changed\n")
    good = run("diff", "--binary")
    (repo / "b").write_text("outside\n")
    extra = run("diff", "--binary")
    run("restore", ".")
    # Keep an unrelated change staged. Even a successful check must leave it alone.
    (repo / "b").write_text("local\n")
    run("add", "b")
    paths, evidence, patch = (root / name for name in ("paths", "evidence", "patch"))

    def inventory():
        return {p.relative_to(repo): p.read_bytes() for p in repo.rglob("*") if p.is_file()}

    original = inventory()

    def check(data=good, allowed="a\n", head=base, program=pin, passed=False, **change):
        paths.write_text(allowed)
        patch.write_bytes(data)
        record = dict(version=1, base=head, author="alice", sha256=sha(data))
        record.update(change)
        evidence.write_text(json.dumps(record))
        p = subprocess.run([cli, "check-delta", repo, scratch, head, "alice", program,
                            paths, evidence, patch], capture_output=True, timeout=90)
        assert inventory() == original and not list(scratch.iterdir())
        if not passed:
            assert p.returncode == 1 and not p.stdout, (p.returncode, p.stdout, p.stderr)
            return
        assert p.returncode == 0, p.stderr
        tree, digest = p.stdout.decode().split()
        assert digest == sha(evidence.read_bytes())
        return tree

    tree = check(passed=True)
    assert check(passed=True) == tree
    abandoned = scratch / ("delta-" + sha(evidence.read_bytes()) + "-0")
    abandoned.mkdir()
    (abandoned / "marker").write_bytes(b"reserved")
    replay = subprocess.run([cli, "check-delta", repo, scratch, base, "alice", pin,
                             paths, evidence, patch], capture_output=True, timeout=90, check=True)
    assert replay.stdout.decode().split() == [tree, sha(evidence.read_bytes())]
    assert list(scratch.iterdir()) == [abandoned] and inventory() == original
    assert (abandoned / "marker").read_bytes() == b"reserved"
    (abandoned / "marker").unlink()
    abandoned.rmdir()
    check(extra)
    check(allowed="b\n")
    check(head="1" * 40)
    check(author="other")
    check(sha256=sha(extra))
    check(program="0" * 64)
    check(b"")
    check(b"broken")
    check(b"x" * 1048577)
    check(version=2)
    check(version=1.5)
    rename = b"diff --git a/a b/c\nsimilarity index 100%\nrename from a\nrename to c\n"
    check(rename, allowed="c\n")
    check(rename, allowed="a\n")
    check(rename, allowed="a\nc\n", passed=True)
    check(allowed="a\na/sub\n")
    check(changed=["a"])
    run("reset", "--hard", "HEAD")
    run("apply", "--index", str(patch))
    assert run("write-tree").decode().strip() == tree
    print("PASS isolated tree, replay, rename, 15 refusals and unchanged checkout, index and objects")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        sys.exit("python3 -IB delta.py CLI")
    with tempfile.TemporaryDirectory() as work:
        verify(Path(sys.argv[1]).resolve(strict=True), Path(work))
