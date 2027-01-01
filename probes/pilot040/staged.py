"""Verify both Git checks in an isolated checkout with the original HEAD."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

BASE = "1608624d08f099c10fa6703d981e73a976d9769a"
TREE = "91b6d9ca911b3fd86b7ed3f8f145d947384a87a0"
PATCH = "d5160e824e3206499fc38ae1c187a6bfcb2fe27af635e59857939eb769b9f3c6"


def verify(cli, root, source=None, patch=None):
    repo = root / "repo"
    repo.mkdir()
    git = "/usr/bin/git"
    env = dict(PATH="/usr/bin:/bin", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
    pin = sha256(Path(git).read_bytes()).hexdigest()

    def run(*args, data=None):
        return subprocess.run([git, *args], cwd=repo, env=env, input=data, capture_output=True,
                              timeout=120, check=True).stdout.decode().strip()

    run("init", "-q")
    if source:
        (repo / ".git/objects/info/alternates").write_text(str(source / "objects") + "\n")
        raw = patch.read_bytes()
        assert sha256(raw).hexdigest() == PATCH
        run("checkout", "--detach", BASE)
        run("apply", "--index", "--whitespace=error-all", "-", data=raw)
    else:
        (repo / "a").write_text("base\n")
        run("add", "a")
        run("-c", "user.name=Test", "-c", "user.email=t@example.org", "commit", "-qm", "base")
        (repo / "a").write_text("good\n")
        run("add", "a")
    base = run("rev-parse", "HEAD")
    tree = run("write-tree")
    if source:
        assert (base, tree) == (BASE, TREE)

    def check(label, expected=tree, head=base, program=pin, passed=False):
        index = (repo / ".git/index").read_bytes()
        trace = root / label
        p = subprocess.run(["strace", "-f", "-qq", "-e", "trace=execve,execveat", "-e", "signal=none",
                            "-o", trace, cli, "check-staged", repo, head, expected, program],
                           capture_output=True, timeout=180, env=env)
        assert (repo / ".git/index").read_bytes() == index
        if passed:
            assert p.returncode == 0 and p.stdout == (tree + "\n").encode(), p.stderr
            lines = trace.read_text()
            for args in ('"diff", "--check", "HEAD"', '"diff", "--cached", "--check"'):
                assert lines.count(args) == 1, lines
        else:
            assert p.returncode == 1 and not p.stdout, label
        return p.stdout

    assert check("first", passed=True) == check("repeat", passed=True)
    check("base", head="1" * 40)
    check("tree", expected=base)
    check("git", program="0" * 64)
    dirty = repo / "untracked"
    dirty.write_text("extra\n")
    check("extra")
    dirty.unlink()
    if not source:
        (repo / "a").write_text("dirty\n")
        check("dirty")
        (repo / "a").write_text("trailing  \n")
        run("add", "a")
        check("index")
        check("whitespace", expected=run("write-tree"))
    print("PASS staged and HEAD checks, replay, drift refusals, index unchanged", base, tree)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 4):
        sys.exit("python3 -IB staged.py CLI [BARE_REPO COMBINED_PATCH]")
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(sys.argv[1]).resolve(strict=True), Path(tmp),
               *(Path(p).resolve(strict=True) for p in sys.argv[2:]))
