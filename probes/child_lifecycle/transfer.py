"""Reconstruct the child commit independently before managed cleanup."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def inventory(git, base, head):
    git("merge-base", "--is-ancestor", base, head)
    raw = git("diff-tree", "-r", "--raw", "--no-commit-id", "--no-renames",
              "--no-abbrev", "--ignore-submodules=none", "-z", base, head, "--")
    fields = raw.split(b"\0")
    if fields.pop() or not fields or len(fields) % 2:
        raise ValueError("empty or incomplete transfer")
    result = {}
    for header, path in zip(fields[::2], fields[1::2]):
        old, mode, before, after, status = header.decode("ascii").split()
        if "160000" in (old[1:], mode) or status not in ("A", "D", "M", "T"):
            raise ValueError("unsupported transfer entry")
        result[path.decode("utf8")] = [mode, after]
    return result


def document(data, bundle, git):
    work = data["work"]
    source, base, candidate = data["head"], work["base"], work["transfer"]
    if not bundle.is_file() or bundle.resolve(strict=True) != bundle:
        raise ValueError("missing source archive")
    payload = bundle.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        def restore(*args):
            return subprocess.check_output(
                ["/usr/bin/git", "--no-replace-objects", "-C", tmp, *args],
                env=dict(PATH="/usr/bin:/bin", HOME=tmp, GIT_CONFIG_NOSYSTEM="1",
                         GIT_CONFIG_GLOBAL="/dev/null"), timeout=60, stderr=subprocess.PIPE)

        restore("init", "--bare", "-q")
        copy = Path(tmp) / "child.bundle"
        copy.write_bytes(payload)
        restore("bundle", "verify", str(copy))
        if restore("bundle", "list-heads", str(copy)) != (source + " HEAD\n").encode():
            raise ValueError("wrong source revision")
        restore("bundle", "unbundle", str(copy))
        restore("fsck", "--strict", "--full", source)
        original = inventory(restore, base, source)
    release = inventory(git, base, candidate)
    if original.keys().isdisjoint(release):
        raise ValueError("no transferred paths")
    entries = []
    for path in sorted(original.keys() | release.keys()):
        a, b = original.get(path), release.get(path)
        outcome = ("added" if a is None else "retained" if b is None else
                   "identical" if a == b else "edited")
        entries.append(dict(path=path, source=a, release=b, disposition=outcome))
    manifest = dict(version="managed-transfer-v1", ticket=data["ticket"],
                    thread=data["threadId"], parent=data["parentThreadId"],
                    base=base, source=source, candidate=candidate,
                    bundle=hashlib.sha256(payload).hexdigest(), entries=entries)
    return json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
