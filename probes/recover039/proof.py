"""Exercise `alula recover` over the real CLI and a file queue, without a mock.

The receiving party is the pair of functions below: `accept` reads one record of
`outbox/` and writes the exact receipt to `receipts/` (written whole, then
renamed). Nothing is sent by the CLI, so "accepted" is counted by the receiver
and compared with the journal and the files.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

CLI = Path(sys.argv[1]).resolve(strict=True)
AUTH = "auth-recover039"
ITEMS = 100
REFUSED = ("k011", "k042")
LOST = "k077"
LIMIT, WIDTH = 2, 100


def run(root, *args, rc=0, authority=None):
    env = {k: v for k, v in os.environ.items() if k != "ALULA_RECOVER_AUTHORITY"}
    if authority is not None:
        env["ALULA_RECOVER_AUTHORITY"] = authority
    p = subprocess.run([CLI, "recover", *args], cwd=root, capture_output=True, env=env, timeout=120)
    assert p.returncode == rc, (args, rc, p.returncode, p.stdout[-2000:], p.stderr[-2000:])
    return p.stdout.decode(), p.stderr.decode()


def report(out):
    o = json.loads(out)
    rows = {r["key"]: r for r in o["items"]}
    assert len(o["items"]) == len(rows)
    return o["fingerprint"], rows, o["summary"]


def plan(root, rc=0):
    return report(run(root, "--plan", root, "--json", rc=rc)[0])


def manifest(items, **change):
    m = dict(batch="release-039", items=[dict(key=k, intent=f"work-{k}") for k in items],
             limit=LIMIT, width=WIDTH, scope="grant-039", owner="owner-1", revision=1, authority=AUTH)
    m.update(change)
    return m


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_RDONLY)
    os.fsync(fd)
    os.close(fd)


def fixture(m):
    root = Path(tempfile.mkdtemp(prefix="recover039-"))
    write(root / "manifest.json", json.dumps(m).encode())
    return root


def receipt_for(record):
    o = json.loads(record.read_bytes())
    receipt = dict(identity=o["identity"], key=o["key"], intent=o["intent"], attempt=o["attempt"],
                   receipt=f"rcpt-{o['key']}-{o['attempt']}", result=f"done-{o['key']}")
    return receipt


def accept(root, record):
    """The receiver takes one intention and answers its exact receipt."""
    receipt = receipt_for(record)
    write(root / "receipts" / f"{receipt['identity']}.json", json.dumps(receipt).encode())


def accept_all(root, keys, attempt):
    taken = []
    for record in sorted((root / "outbox").glob("*.json")):
        o = json.loads(record.read_bytes())
        if o["key"] in keys and o["attempt"] == attempt and not (root / "receipts" / record.name).exists():
            accept(root, record)
            taken.append(o["key"])
    assert sorted(taken) == sorted(keys), taken
    return len(taken)


def names(root, part):
    folder = root / part
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else None


def journal(root):
    lines = (root / "batch.journal").read_text().splitlines()
    counts = dict(intend=0, admit=0, applied=0, refused=0, lost=0, resolved=0)
    ids = dict(intend=[], admit=[])
    for line in lines:
        words = line.split(" ")
        kind = words[0]
        if kind in ("intend", "admit"):
            counts[kind] += 1
            ids[kind].append(words[1])
        elif kind == "done":
            counts[words[2]] += 1
        else:
            assert kind == "resolved" and words[2] == "applied" and len(words) == 5, line
            counts["resolved"] += 1
    assert len(set(ids["intend"])) == counts["intend"] and len(set(ids["admit"])) == counts["admit"], "a repeated line"
    return counts, ids


def tree(root):
    """Every file with its bytes and times: what "only reads" must keep the same."""
    seen = {}
    for base, dirs, files in os.walk(root):
        for name in dirs + files:
            p = Path(base) / name
            st = p.lstat()
            digest = sha256(p.read_bytes()).hexdigest() if p.is_file() else ""
            seen[str(p.relative_to(root))] = (st.st_mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns, digest)
    return seen


def counts(rows, **want):
    got = {}
    for row in rows.values():
        got[row["disposition"]] = got.get(row["disposition"], 0) + 1
    assert got == want, (got, want)


def case_97_2_1():
    keys = [f"k{i:03d}" for i in range(ITEMS)]
    plain = sorted(set(keys) - set(REFUSED) - {LOST})
    root = fixture(manifest(keys))
    try:
        before = tree(root)
        _, err = run(root, "--plan", root, "--json", rc=3)
        assert "not started" in err, err
        assert tree(root) == before, "--plan made something before --init"
        out, _ = run(root, "--init", root, "--json")
        assert json.loads(out)["input"] == sha256((root / "manifest.json").read_bytes()).hexdigest()
        counts_, ids = journal(root)
        assert counts_["intend"] == ITEMS and counts_["admit"] == 0, counts_
        assert len(list(root.glob("batch.*.body"))) == ITEMS
        assert names(root, "outbox") == [] and names(root, "receipts") == []
        assert (root / "batch.input").read_text().strip() == json.loads(out)["input"]

        # --plan only reads: two plans, one fingerprint, the same tree.
        before = tree(root)
        fp1, rows, s = plan(root)
        counts(rows, ready=ITEMS)
        assert all(r["attempt"] == 1 and r["attempts"] == 0 for r in rows.values()) and s["admitted"] == 0
        assert plan(root)[0] == fp1 and tree(root) == before, "--plan changed the folder"

        # --apply needs the authority of the manifest; without it nothing is written.
        run(root, "--apply", root, fp1, rc=3)
        run(root, "--apply", root, fp1, rc=3, authority="other")
        assert tree(root) == before, "a refused --apply wrote something"

        # Two refusals recorded before the send with a proof: no record goes to the queue for them.
        for key in REFUSED:
            write(root / "refused" / key, b"quota exceeded before the send\n")
        out, _ = run(root, "--apply", root, fp1, "--json", rc=1, authority=AUTH)
        fp, rows, s = report(out)
        assert fp == fp1 and s["admitted"] == ITEMS
        counts(rows, unknown=ITEMS - len(REFUSED), refused=len(REFUSED))
        assert len(list((root / "outbox").glob("*.json"))) == ITEMS - len(REFUSED)
        c, ids = journal(root)
        assert c == dict(intend=ITEMS, admit=ITEMS, applied=0, refused=len(REFUSED), lost=ITEMS - len(REFUSED), resolved=0), c
        assert rows[LOST]["attempts"] == 1 and rows[LOST]["disposition"] == "unknown"

        # The receiver takes 97 intentions; the lost one has no receipt and stays unknown.
        assert accept_all(root, plain, 1) == len(plain)
        out, err = run(root, "--reconcile", root, "--json", rc=1)
        fp, rows, s = report(out)
        counts(rows, finished=len(plain), unknown=1, refused=len(REFUSED))
        assert s["admitted"] == 0 and not err
        c, _ = journal(root)
        assert c["resolved"] == len(plain) and c["admit"] == ITEMS, "a reconciliation admitted something"
        assert len(list((root / "outbox").glob("*.json"))) == ITEMS - len(REFUSED)

        # Stale pins: the plan before the receipts is refused before the queue.
        before = tree(root)
        _, err = run(root, "--apply", root, fp1, rc=3, authority=AUTH)
        assert "stale batch review" in err, err
        assert tree(root) == before, "a stale --apply wrote something"
        fp2, rows, s = plan(root)
        assert fp2 != fp1
        counts(rows, finished=len(plain), ready=len(REFUSED), unknown=1)
        assert all(rows[k]["attempt"] == 2 for k in REFUSED)

        # The two proven refusals are repeated (attempt 2); the lost one is not.
        for key in REFUSED:
            (root / "refused" / key).unlink()
        out, _ = run(root, "--apply", root, fp2, "--json", rc=1, authority=AUTH)
        fp, rows, s = report(out)
        counts(rows, finished=len(plain), unknown=1 + len(REFUSED))
        assert s["admitted"] == len(REFUSED), s
        records = [json.loads(p.read_bytes()) for p in (root / "outbox").glob("*.json")]
        assert len(records) == ITEMS and len({r["identity"] for r in records}) == len(records)
        assert all(r["attempt"] == 2 for r in records if r["key"] in REFUSED)
        c, ids = journal(root)
        assert c["admit"] == ITEMS + len(REFUSED)
        assert len(list((root / "outbox").glob("*.json"))) == ITEMS
        assert sum(json.loads(p.read_bytes())["key"] == LOST for p in (root / "outbox").glob("*.json")) == 1

        # A reconciliation without a receipt repeats nothing.
        before = journal(root)
        out, err = run(root, "--reconcile", root, "--json", rc=1)
        fp3, rows, s = report(out)
        assert journal(root) == before, "a reconciliation without a receipt wrote a result"
        counts(rows, finished=len(plain), unknown=1 + len(REFUSED))
        assert names(root, "outbox") and len(names(root, "outbox")) == ITEMS

        # The receiver takes the two retries; the lost one still waits.
        assert accept_all(root, REFUSED, 2) == len(REFUSED)
        out, err = run(root, "--reconcile", root, "--json", rc=1)
        fp3, rows, s = report(out)
        counts(rows, finished=ITEMS - 1, unknown=1)
        assert s["admitted"] == 0
        c, _ = journal(root)
        assert c["admit"] == ITEMS + len(REFUSED) and c["resolved"] == ITEMS - 1

        # The lost answer: a wrong receipt, then the right one. Wrong ones leave everything as it was.
        lost = json.loads(next((root / "outbox").glob("*.json")).read_bytes())
        lost = next(r for r in (json.loads(p.read_bytes()) for p in (root / "outbox").glob("*.json")) if r["key"] == LOST)
        path = root / "receipts" / f"{lost['identity']}.json"
        wrong = [dict(identity="0" * 64), dict(key="k000"), dict(intent="work-other"), dict(attempt=2),
                 dict(receipt=""), dict(result=""), dict(result="two\nlines"), dict(extra="field")]
        for change in wrong:
            write(path, json.dumps(dict(receipt_for(root / "outbox" / f"{lost['identity']}.json"), **change)).encode())
            before = journal(root)
            out, err = run(root, "--reconcile", root, "--json", rc=1)
            fp, rows, s = report(out)
            assert f"{LOST} receipt rejected" in err, err
            counts(rows, finished=ITEMS - 1, unknown=1) and s["admitted"] == 0
            assert journal(root) == before, "a wrong receipt changed the journal"
        for data in (b"{", b"\xff\xfe", b"[]", b""):
            write(path, data)
            before = journal(root)
            out, err = run(root, "--reconcile", root, "--json", rc=1)
            assert f"{LOST} receipt rejected" in err and journal(root) == before, (err, data)
        # a receipt of another attempt under the name of this one
        write(path, json.dumps(dict(receipt_for(root / "outbox" / f"{lost['identity']}.json"), attempt=LIMIT + 1)).encode())
        before = journal(root)
        out, err = run(root, "--reconcile", root, "--json", rc=1)
        assert f"{LOST} receipt rejected" in err and journal(root) == before

        before = tree(root)
        out, err = run(root, "--plan", root, "--json")
        fp4, rows, s = report(out)
        counts(rows, finished=ITEMS - 1, unknown=1)
        assert tree(root) == before, "--plan changed the folder"

        # The right receipt: the item is finished, nothing is repeated.
        c0, _ = journal(root)
        accept(root, root / "outbox" / f"{lost['identity']}.json")
        out, err = run(root, "--reconcile", root, "--json", rc=0)
        fp5, rows, s = report(out)
        counts(rows, finished=ITEMS)
        assert s["admitted"] == 0
        assert not err and fp5 != fp4
        c, _ = journal(root)
        assert c["admit"] == c0["admit"] and c["resolved"] == ITEMS
        # The old pins stay stale; a finished batch admits nothing.
        before = tree(root)
        run(root, "--apply", root, fp4, rc=3, authority=AUTH)
        run(root, "--apply", root, fp2, rc=3, authority=AUTH)
        assert tree(root) == before
        fp, rows, s = plan(root)
        assert fp == fp5 and s["admitted"] == 0
        counts(rows, finished=ITEMS)
        out, err = run(root, "--apply", root, fp, "--json", rc=0, authority=AUTH)
        fp, rows, s = report(out)
        assert s["admitted"] == 0 and not err
        c, ids = journal(root)
        # Every attempt has its own identity: the two repeats add an intend, an admit and a lost line each.
        assert c == dict(intend=ITEMS + len(REFUSED), admit=ITEMS + len(REFUSED), applied=0, refused=len(REFUSED), lost=ITEMS, resolved=ITEMS), c
        assert len(set(ids["admit"])) == ITEMS + len(REFUSED)
        assert len(list((root / "outbox").glob("*.json"))) == ITEMS
        assert len(list((root / "receipts").glob("*.json"))) == ITEMS
        return dict(files=dict(outbox=ITEMS, receipts=ITEMS, bodies=ITEMS),
                    admissions=c["admit"], acceptances=len(plain) + len(REFUSED) + 1)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def case_concurrent(rounds=5):
    keys = [f"k{i:03d}" for i in range(ITEMS)]
    seen = []
    for n in range(rounds):
        root = fixture(manifest(keys))
        try:
            run(root, "--init", root)
            fp, rows, s = plan(root)
            counts(rows, ready=ITEMS)
            env = dict(os.environ, ALULA_RECOVER_AUTHORITY=AUTH)
            procs = [subprocess.Popen([CLI, "recover", "--apply", root, fp, "--json"], cwd=root, env=env,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
            outs = []
            try:
                for p in procs:
                    try:
                        out, err = p.communicate(timeout=120)
                        outs.append((p.returncode, out.decode(), err.decode()))
                    except subprocess.TimeoutExpired:
                        outs.append(("timeout", "", ""))
            finally:
                # both children are gone before the folder is removed
                for p in procs:
                    if p.poll() is None:
                        p.kill()
                    p.wait(timeout=30)
            good = [o for o in outs if o[0] == 1]
            bad = [o for o in outs if o[0] == 3]
            assert len(good) == 1 and len(bad) == 1, outs
            fp2, rows, s = report(good[0][1])
            counts(rows, unknown=ITEMS)
            assert s["admitted"] == ITEMS
            assert "batch unavailable or busy" in bad[0][2] or "stale batch review" in bad[0][2], bad
            records = [p.name for p in (root / "outbox").glob("*.json")]
            assert len(records) == len(set(records)) == ITEMS, "a record was replaced or doubled"
            c, ids = journal(root)
            assert c["admit"] == c["intend"] == c["lost"] == ITEMS and len(set(ids["admit"])) == ITEMS
            assert names(root, "receipts") == []
            seen.append(bad[0][2].strip())
        finally:
            shutil.rmtree(root, ignore_errors=True)
    return seen


def case_owner():
    keys = [f"k{i:03d}" for i in range(3)]
    root = fixture(manifest(keys))
    other = fixture(manifest(keys, owner="owner-2"))
    try:
        run(root, "--init", root)
        run(other, "--init", other)
        fp1, _, _ = plan(root)
        fp2, _, _ = plan(other)
        assert fp1 != fp2, "the owner is not in the fingerprint"
        # The journal of another owner is another review: the first pin is stale there.
        run(other, "--apply", other, fp1, rc=3, authority=AUTH)
        assert names(other, "outbox") == []
        # Mutate one field at a time after the reviewed fingerprint was issued.
        original = (root / "manifest.json").read_bytes()
        changes = dict(batch="release-2", limit=3, width=50, scope="grant-2",
                       owner="owner-2", revision=2, authority="auth-2")
        for field in [*changes, "key", "intent", "order"]:
            m = json.loads(original)
            if field == "order":
                m["items"].reverse()
            elif field in ("key", "intent"):
                m["items"][0][field] = "other"
            else:
                m[field] = changes[field]
            assert m != json.loads(original), field
            write(root / "manifest.json", json.dumps(m).encode())
            before = tree(root)
            for mode in (["--plan", root, "--json"], ["--apply", root, fp1], ["--reconcile", root, "--json"]):
                _, err = run(root, *mode, rc=3, authority=m["authority"])
                assert err.strip() in ("alula recover: manifest.json changed since --init",
                                       "alula recover: batch manifest changed"), (field, err)
                assert tree(root) == before, (field, mode)
            run(root, "--init", root, rc=3)
            assert tree(root) == before, field
        run(other, "--apply", other, fp2, rc=1, authority=AUTH)
        assert len(names(other, "outbox")) == 3
        # The authority is asked of the environment, not of the fingerprint.
        (root / "manifest.json").write_bytes(original)
        fp1, _, _ = plan(root)
        run(root, "--apply", root, fp1, rc=3, authority="another")
        run(root, "--apply", root, fp1, rc=3)
        assert names(root, "outbox") == []
    finally:
        shutil.rmtree(root, ignore_errors=True); shutil.rmtree(other, ignore_errors=True)


def case_limits():
    """What the CLI does today at the edges of the contract; see README, Limitations."""
    keys = ["k000", "k001"]
    # A second refusal of the same item spends the limit: the plan says exhausted, nothing is repeated.
    root = fixture(manifest(keys))
    try:
        run(root, "--init", root)
        for key in keys:
            write(root / "refused" / key, b"proof\n")
        fp, rows, s = plan(root)
        run(root, "--apply", root, fp, rc=1, authority=AUTH)
        for key in keys:
            (root / "refused" / key).unlink()
        fp, rows, s = plan(root)
        counts(rows, ready=len(keys))
        write(root / "refused" / "k000", b"proof again\n")
        run(root, "--apply", root, fp, rc=1, authority=AUTH)
        fp, rows, s = plan(root)
        counts(rows, exhausted=1, unknown=1)
        assert rows["k000"]["attempts"] == LIMIT
        c, _ = journal(root)
        assert c["admit"] == 4 and c["refused"] == 3, c
        fp, rows, s = plan(root)
        counts(rows, exhausted=1, unknown=1)
        run(root, "--apply", root, fp, rc=1, authority=AUTH)
        assert journal(root)[0]["admit"] == 4, "an exhausted or unknown item was repeated"
    finally:
        shutil.rmtree(root, ignore_errors=True)
    # `refused` that is a plain file: nothing proves a refusal, every attempt is unknown, admitted counts them.
    root = fixture(manifest(keys))
    try:
        run(root, "--init", root)
        (root / "refused").write_bytes(b"")
        fp, _, _ = plan(root)
        out, _ = run(root, "--apply", root, fp, "--json", rc=1, authority=AUTH)
        fp, rows, s = report(out)
        counts(rows, unknown=len(keys))
        assert s["admitted"] == len(keys) and names(root, "outbox") == []
        assert journal(root)[0]["lost"] == len(keys)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    # An empty proof proves nothing: the attempt is admitted in the journal, is not put into the queue
    # and stays unknown without a record to answer.
    root = fixture(manifest(keys))
    try:
        run(root, "--init", root)
        write(root / "refused" / "k000", b"  \n")
        fp, _, _ = plan(root)
        out, _ = run(root, "--apply", root, fp, "--json", rc=1, authority=AUTH)
        fp, rows, s = report(out)
        counts(rows, unknown=len(keys))
        assert len(names(root, "outbox")) == len(keys) - 1
        assert journal(root)[0]["refused"] == 0 and journal(root)[0]["lost"] == len(keys)
        fp, rows, s = plan(root)
        counts(rows, unknown=len(keys))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    # Wrong use: the codes 2 before anything is read.
    root = fixture(manifest(keys))
    try:
        for args in (["--plan", root, "--json", "--json"], ["--apply", root], ["--apply", root, "zz"],
                     ["--plan", str(root / "manifest.json")], ["--init", str(root / "nothing")],
                     ["--plan", root, "--init", root]):
            run(root, *args, rc=2)
        m = manifest(keys, extra=1)
        write(root / "manifest.json", json.dumps(m).encode())
        run(root, "--init", root, rc=2)
        assert names(root, "outbox") is None
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    cases = [("97-2-1", case_97_2_1), ("two applies at once", case_concurrent),
             ("owner and authority", case_owner), ("limits and wrong use", case_limits)]
    for name, case in cases:
        result = case()
        print(f"PASS {name}" + (f": {result}" if result else ""))
    print(f"{len(cases)} of {len(cases)} recover cases passed")


if __name__ == "__main__":
    main()
