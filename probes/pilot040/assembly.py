"""Verify historical Pilot evidence in an isolated index. Never authorize a merge."""
from hashlib import sha256
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile

BASE = "1608624d08f099c10fa6703d981e73a976d9769a"
TREE = "91b6d9ca911b3fd86b7ed3f8f145d947384a87a0"
PATCH = "d5160e824e3206499fc38ae1c187a6bfcb2fe27af635e59857939eb769b9f3c6"
CHECK_ID = "f09dccf4609c67f022208f387737ebc9620683942e261e4e0acdd33c864e8dea"
UV = "1cfa32ff59c076ffb6ed735bbc8c18361558661f"


def verify(repo, review, checks, root, cli=None):
    identity = (checks / "identity").read_bytes()
    assert sha256(identity).hexdigest() == CHECK_ID, "wrong Pilot check identity"
    assert identity.startswith(f"{BASE}\n{TREE}\n".encode())
    objects = root / "objects"
    objects.mkdir()
    env = dict(PATH="/usr/bin:/bin", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
               GIT_DIR=str(repo), GIT_INDEX_FILE=str(root / "index"),
               GIT_OBJECT_DIRECTORY=str(objects), GIT_ALTERNATE_OBJECT_DIRECTORIES=str(repo / "objects"))

    def git(*args, data=None):
        return subprocess.run(["git", *args], cwd=root, env=env, input=data, check=True,
                              stdout=subprocess.PIPE, timeout=120).stdout

    if cli:
        checkout = root / "checkout"
        subprocess.run(["/usr/bin/git", "init", "-q", checkout], check=True, timeout=30,
                       env=dict(PATH="/usr/bin:/bin", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1"))
        (checkout / ".git/objects/info/alternates").write_text(str(repo / "objects") + "\n")
        (checkout / ".git/HEAD").write_text(BASE + "\n")
        pin = sha256(Path("/usr/bin/git").read_bytes()).hexdigest()

    def observe(data, paths, author, digest, expected):
        if not cli:
            return
        evidence = json.dumps(dict(version=1, base=BASE, author=author, sha256=digest)).encode()
        (root / "paths").write_bytes(b"".join(p + b"\n" for p in sorted(paths)))
        (root / "evidence").write_bytes(evidence)
        (root / "patch").write_bytes(data)
        result = subprocess.run([cli, "check-delta", checkout, root, BASE, author, pin,
                                 root / "paths", root / "evidence", root / "patch"],
                                check=True, capture_output=True, timeout=180)
        assert result.stdout == f"{expected} {sha256(evidence).hexdigest()}\n".encode()

    patch = (review / "combined.patch").read_bytes()
    assert sha256(patch).hexdigest() == PATCH
    assert (review / "manifest").read_bytes() == f"{BASE}\n{TREE}\n{PATCH}\n".encode()
    included = (review / "included").read_bytes()
    assert sha256(included).hexdigest() == "261b394767b3dd6ac40a4e12eb774b189e6f6f3a018d7f509532ab85d52d7f95"
    rows = included.splitlines()
    assert len(rows) == 12 and len({row.split(b"\t")[0] for row in rows}) == 12
    assert all(re.fullmatch(rb"[0-9a-f]{64}\t[0-9a-f]{64}\t[0-9a-f]{40}", row) for row in rows)
    patches = []
    items = []
    reviewers = set()
    occupied = set()
    for i, row in enumerate(rows):
        key, digest, tree = row.decode("ascii").split("\t")
        job = review.parents[1] / "independent" / key
        run = job / ("resolution/run" if i in (9, 10) else "run")
        task = run / "wave-1/task-1"
        decision = (run / "decision").read_bytes()
        attempts = re.findall(rb"^[ \t]*attempt\b[^\n]*", decision, re.M)
        assert len(attempts) == 1, i
        selected = re.fullmatch(rb"attempt\t([1-9][0-9]*)", attempts[0])
        assert selected, i
        attempt = task / ("try-" + selected[1].decode())
        author = (attempt / "author.id").read_bytes().removesuffix(b"\n")
        reviewer = (attempt / "reviewer.id").read_bytes().removesuffix(b"\n")
        assert all(re.fullmatch(rb"thr_[a-z0-9]+", x) for x in (author, reviewer)), i
        assert author != reviewer and reviewer not in reviewers, i
        reviewers.add(reviewer)
        receipt = author + b"\t" + digest.encode() + b"\n"
        for name in ("author.receipt", "passed"):
            assert (attempt / name).read_bytes() == receipt, (i, name)
        assert (attempt / "reviewer.verified").read_bytes() == b"true\n", i
        assert (attempt / "reviewer.report").read_bytes().splitlines()[-1] == b"APPROVE " + digest.encode(), i
        delta = (review / f"{i}.patch").read_bytes()
        assert delta and sha256(delta).hexdigest() == digest and delta == (task / "approved.patch").read_bytes(), i
        assert (attempt / "change.patch").read_bytes() == delta, i
        if i == 9:
            for record in (job / "focus.owner", run.parent / "focus.owner"):
                assert record.read_bytes() == author + b"\n", record
            assert (run / "plan/1.patch").read_bytes() == delta
        git("read-tree", BASE)
        git("apply", "--cached", "--whitespace=error-all", "-", data=delta)
        assert git("write-tree") == f"{tree}\n".encode(), i
        changed = set(git("diff", "--cached", "--no-renames", "--name-only", "-z", BASE).split(b"\0")[:-1])
        declared = (run / "plan/1.paths").read_bytes()
        if i == 11:
            extra = b"novac/src/check/record_variant.nv\n"
            for name in ("try-1/requested", "try-1/additional.reserve", "granted"):
                assert (task / name).read_bytes() == extra, name
            assert (run / "events").read_bytes().splitlines()[2:7] == [
                b"collect\t1\t1\t1", b"scope\t1\t1\t1", b"grant\t1\t1\t1",
                b"revise\t1\t2\t1", b"collect\t1\t2\t1"]
            grant = (run / "perform-grant-1-1-1/output").read_bytes().splitlines()
            assert len(grant) == 3 and grant[1] == b"finished Done" and grant[2].startswith(b"0::")
            for n in (1, 2):
                trial = task / f"try-{n}"
                trial_patch = (trial / "change.patch").read_bytes()
                git("read-tree", BASE)
                git("apply", "--cached", "-", data=trial_patch)
                paths = git("diff", "--cached", "--no-renames", "--name-only", "-z", BASE).split(b"\0")[:-1]
                assert (extra.rstrip() in paths) == (n == 2)
                if n == 2:
                    declared += extra
                    assert (trial / "author.prompt").read_bytes().splitlines()[14:18] == declared.splitlines()
                assert set(paths) <= set(declared.splitlines())
            assert declared == (job / "claim").read_bytes()
        allowed = set(declared.splitlines())
        claim = set((job / "claim").read_bytes().splitlines())
        assert changed and changed <= allowed <= claim and not changed & occupied, i
        observe(delta, allowed, author.decode(), digest, tree)
        if cli:
            (root / f"{i}.patch").write_bytes(delta)
            items.append(dict(author=author.decode(), tree=tree, sha256=digest,
                              paths=[p.decode() for p in sorted(allowed)]))
        occupied.update(changed)
        patches.append(delta)
    git("read-tree", BASE)
    for delta in patches:
        git("apply", "--cached", "--whitespace=error-all", "-", data=delta)
    assert git("write-tree") == f"{TREE}\n".encode()
    git("read-tree", BASE)
    git("apply", "--cached", "--whitespace=error-all", "-", data=patch)
    assert git("write-tree") == f"{TREE}\n".encode()
    assert git("diff", "--binary", "--abbrev=10", BASE, TREE) == patch
    # Synthetic test identity for the combined file, never a reviewer receipt.
    observe(patch, occupied, "fixture-assembly", PATCH, TREE)
    if cli:
        manifest = json.dumps(dict(version=1, items=items)).encode()
        (root / "manifest.json").write_bytes(manifest)
        binding = sha256(manifest).hexdigest()
        combined = subprocess.run([cli, "check-combined", checkout, root, BASE, pin, root, binding],
                                  check=True, capture_output=True, timeout=600)
        assert combined.stdout == f"{TREE} {binding}\n".encode()
        print("PASS CLI trees: 12 individual patches, independent assembly and combined patch")
    path = "compiler-codegen/nova_rt/libuv"
    assert git("ls-tree", TREE, path) == f"160000 commit {UV}\t{path}\n".encode()
    assert (checks / "identity").read_bytes() == identity, "Pilot check identity changed"
    assert (checks / "results.tsv").read_bytes() == b"".join(f"{i}\t0\n".encode() for i in range(1, 15))
    assert (checks / "result").read_bytes() == f"tree\t{TREE}\nchecks\t14\nfailed\t0\nnext\tReview\n".encode()
    print("PASS reference only: combined tree, libuv gitlink, 12 entries, 14 recorded checks, Review")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (4, 5):
        sys.exit("python3 -IB assembly.py BARE_REPO REVIEW_DIR CHECK_DIR [CLI]")
    with tempfile.TemporaryDirectory() as tmp:
        verify(*(Path(p).resolve(strict=True) for p in sys.argv[1:4]), Path(tmp),
               Path(sys.argv[4]).resolve(strict=True) if len(sys.argv) == 5 else None)
