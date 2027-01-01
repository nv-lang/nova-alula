"""Test-only owner, independent of the machine's digest calculation."""
import hashlib
import json


def digest(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def owner_digest(x):
    parts = [x["evidence"]]
    for field in ("parent", "server", "project", "host", "program", "folder", "turn", "request"):
        parts.append(digest(x[field]))
    for role in ("author", "reviewer"):
        fields = x[role + "_record"]["fields"]
        parts.append(digest("".join(digest(fields[k]) for k in ("prefix", "issued", "receipt", "completed"))))
    return digest("alula-owner-v1\n" + "".join(parts))


def install(root, original, native=None):
    store = root / "store"
    authority = root / "permits"
    store.mkdir(mode=0o700)
    authority.mkdir(mode=0o700)
    path = store / "owner"
    expected = owner_digest(original).encode("ascii")
    if native is not None and native != expected:
        raise ValueError("native owner projection mismatch")
    with path.open("xb") as f:
        f.write(expected if native is None else native)
    permit = dict(op="ReadIt", fields=dict(name="owner", offset=0, limit=65))
    grant = json.dumps(dict(root=str(store), calls=[permit]))
    (authority / "files.json").write_bytes(grant.encode())
    with (root / "executor.toml").open("a") as out:
        out.write(f'files_authority = "{authority}"\nfiles_grant_sha256 = "{digest(grant)}"\n')
    return path
