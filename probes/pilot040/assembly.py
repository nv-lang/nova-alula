"""Verify the frozen Pilot reference in an isolated index. Never authorize a merge."""
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
import tempfile

BASE = "1608624d08f099c10fa6703d981e73a976d9769a"
TREE = "91b6d9ca911b3fd86b7ed3f8f145d947384a87a0"
PATCH = "d5160e824e3206499fc38ae1c187a6bfcb2fe27af635e59857939eb769b9f3c6"
UV = "1cfa32ff59c076ffb6ed735bbc8c18361558661f"


def verify(repo, review, checks, root):
    objects = root / "objects"
    objects.mkdir()
    env = dict(PATH="/usr/bin:/bin", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
               GIT_DIR=str(repo), GIT_INDEX_FILE=str(root / "index"),
               GIT_OBJECT_DIRECTORY=str(objects), GIT_ALTERNATE_OBJECT_DIRECTORIES=str(repo / "objects"))

    def git(*args, data=None):
        return subprocess.run(["git", *args], cwd=root, env=env, input=data, check=True,
                              stdout=subprocess.PIPE, timeout=120).stdout

    patch = (review / "combined.patch").read_bytes()
    assert sha256(patch).hexdigest() == PATCH
    assert (review / "manifest").read_bytes() == f"{BASE}\n{TREE}\n{PATCH}\n".encode()
    rows = (review / "included").read_bytes().splitlines()
    assert len(rows) == 12 and len({row.split(b"\t")[0] for row in rows}) == 12
    assert all(re.fullmatch(rb"[0-9a-f]{64}\t[0-9a-f]{64}\t[0-9a-f]{40}", row) for row in rows)
    git("read-tree", BASE)
    git("apply", "--cached", "--whitespace=error-all", "-", data=patch)
    assert git("write-tree") == f"{TREE}\n".encode()
    assert git("diff", "--binary", "--abbrev=10", BASE, TREE) == patch
    path = "compiler-codegen/nova_rt/libuv"
    assert git("ls-tree", TREE, path) == f"160000 commit {UV}\t{path}\n".encode()
    assert (checks / "identity").read_bytes().startswith(f"{BASE}\n{TREE}\n".encode())
    assert (checks / "results.tsv").read_bytes() == b"".join(f"{i}\t0\n".encode() for i in range(1, 15))
    assert (checks / "result").read_bytes() == f"tree\t{TREE}\nchecks\t14\nfailed\t0\nnext\tReview\n".encode()
    print("PASS reference only: combined tree, libuv gitlink, 12 entries, 14 recorded checks, Review")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        sys.exit("python3 -IB assembly.py BARE_REPO REVIEW_DIR CHECK_DIR")
    with tempfile.TemporaryDirectory() as tmp:
        verify(*(Path(p).resolve(strict=True) for p in sys.argv[1:]), Path(tmp))
