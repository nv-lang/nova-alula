"""Migration evidence on two prepared instances of one id, from the real CLI, without a live host.

Run: python3 -I proof.py <new alula> <old alula>
Both are the real built CLI; the old one prepares the pinned instance of the old artifact, the new one the instance
of the new artifact and answers `migration-evidence`. The instances are prepared by the local standard executor
(`prepare` only: nothing is started, resumed or supervised) in two private roots, under the same instance id, from
two distinct artifacts. The trusted host is synthetic: a function here that writes the receipt.
"""
import hashlib, json, re, shutil, subprocess as sp, sys, tempfile
from pathlib import Path

new_cli = Path(sys.argv[1]).resolve()
old_cli = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else new_cli
here = Path(__file__).resolve().parent
kit = here.parent / "process039"
ID = "mig-1"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
FIELDS = ("artifact", "contract", "trace_sha256", "snapshot_sha256", "events_sha256", "step", "position")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def tree(root):
    """Every byte under a private root, relative path -> digest."""
    return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)

    def run(args, cwd, rc):
        p = sp.run([a.as_posix() if isinstance(a, Path) else a for a in args], cwd=cwd, capture_output=True, text=True, timeout=90)
        assert p.returncode == rc, (args, p.returncode, p.stdout, p.stderr)
        return p

    def prepare(cli, source, registry, name, private):
        """A private git checkout and a pinned manifest of one exact grant, then `prepare` under one id."""
        area = root / name
        repo = area / "repo"
        sp.run(["git", "init", "-q", repo], check=True)
        (repo / "tracked").write_text(f"{name}\n")
        sp.run(["git", "-C", repo, "add", "tracked"], check=True)
        sp.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "c1"], check=True)
        program = "/usr/bin/git"
        entry = dict(program=program, program_sha256=sha(Path(program).read_bytes()), argv=["diff", "--check", "HEAD"],
                     folder=repo.as_posix(), stdin="", lifetime="foreground",
                     snapshot_id=sp.check_output([cli.as_posix(), "snapshot-id", repo.as_posix(), program], text=True).strip())
        body = json.dumps({"version": 1, "grants": {"diff-check": entry}}).encode()
        (area / "authority").mkdir()
        (area / "authority" / "grant.json").write_bytes(body)
        (area / "executor.toml").write_text(f'authority = "{area.as_posix()}/authority"\ngrant_sha256 = "{sha(body)}"\n'
                                            'timeout_ms = 5000\nstdout_limit = 4096\nstderr_limit = 1024\n')
        (area / "input.json").write_text(json.dumps({k: entry[k] for k in ("program", "argv", "folder", "stdin")}
                                                    | {"grant": "diff-check"}))
        private.mkdir()
        assert run([cli, "prepare", source, "--id", ID, "--registry", registry, "--config", area / "executor.toml",
                    "--input", area / "input.json"], private, 0).stdout == ""
        return private / ".alula" / ID

    # Two distinct artifacts: the same source under another machine name is another machine. Nothing is compiled by
    # hand: each CLI compiles and pins its own source.
    other = root / "other-kit"
    other.mkdir()
    source = (kit / "process.alula.md").read_text()
    assert source.count("ProcessStand") == 2, source
    (other / "process.alula.md").write_text(source.replace("ProcessStand", "ProcessMoved"))
    shutil.copyfile(kit / "registry.md", other / "registry.md")

    old_dir = prepare(old_cli, kit / "process.alula.md", kit / "registry.md", "old", root / "old-root")
    new_dir = prepare(new_cli, other / "process.alula.md", other / "registry.md", "new", root / "new-root")
    old = tree(root / "old-root")
    new = tree(root / "new-root")
    assert old_dir.name == new_dir.name == ID and old_dir != new_dir
    assert (old_dir / "artifact").read_text().strip() != (new_dir / "artifact").read_text().strip()
    assert {p.name for p in old_dir.iterdir()} == {p.name for p in new_dir.iterdir()}
    assert (old_dir / "prepared").read_text().split()[-1] == (old_dir / "artifact").read_text().strip()
    print("PASS two private roots hold the same id of two distinct artifacts, prepared by the standard executor")

    def evidence(*extra, rc, cwd=root / "attest"):
        cwd.mkdir(exist_ok=True)
        p = run([new_cli, "migration-evidence", old_dir, new_dir, *extra], cwd, rc)
        out = p.stdout.strip()
        assert out.startswith("{") and out.endswith("}"), out
        doc = json.loads(out)
        assert doc["format"] == "alula-migration-evidence-v1", doc
        return doc, p

    def side(doc, which):
        s = doc["boundary"][which]
        assert set(s) == set(FIELDS), s
        for f in FIELDS[:5]:
            assert isinstance(s[f], str) and HEX64.match(s[f]), s
        assert isinstance(s["step"], int) and not isinstance(s["step"], bool) and s["step"] >= 1, s
        assert isinstance(s["position"], int) and not isinstance(s["position"], bool) and s["position"] >= 0, s
        return s

    gap, p = evidence(rc=3)
    assert gap["status"] == "gap" and set(gap) == {"format", "status", "boundary"}, gap
    boundary = gap["boundary"]
    assert set(boundary) == {"instance", "from", "to"} and boundary["instance"] == ID, boundary
    frm, to = side(gap, "from"), side(gap, "to")
    assert frm["artifact"] != to["artifact"]
    assert frm["artifact"] == (old_dir / "artifact").read_text().strip() and to["artifact"] == (new_dir / "artifact").read_text().strip()
    for s, d in ((frm, old_dir), (to, new_dir)):
        events = d / "inst.events"
        assert s["events_sha256"] == sha(events.read_bytes()) and s["snapshot_sha256"] == sha((d / "inst.snapshot").read_bytes()), s
        assert s["step"] == json.loads(events.read_bytes().splitlines()[-1])["step"], s
    print("PASS without evidence rc3 status gap names both sides of one instance by bytes of the real files")

    # A repeated call and a call from another directory: the same answer, the same bytes.
    assert evidence(rc=3)[0] == gap and evidence(rc=3, cwd=root / "elsewhere")[0] == gap
    assert tree(root / "old-root") == old and tree(root / "new-root") == new
    print("PASS the gap is stable, read-only and independent of the working directory")

    def host(receipt, doc, **change):
        """The synthetic trusted host: a receipt over the exact boundary, bound by the digest of its file."""
        body = dict(format="alula-migration-receipt-v1", decision="migrated", commit="c7f3-0001", boundary=doc["boundary"])
        body.update(change)
        receipt.write_text(json.dumps(body))
        return ["--receipt", receipt.as_posix(), "--trusted-sha256", sha(receipt.read_bytes())]

    receipt = root / "attest" / "receipt.json"
    done, _ = evidence(*host(receipt, gap), rc=0)
    assert done["status"] == "attested" and done["receipt_sha256"] == sha(receipt.read_bytes()), done
    assert tree(root / "old-root") == old and tree(root / "new-root") == new
    print("PASS a receipt of the trusted host over the exact boundary: rc0 status attested, no file changed")

    # Invalid evidence: rc1, still JSON, still no change. Each case is a change of the receipt or of the digest.
    def changed(**change):
        return dict(format="alula-migration-receipt-v1", decision="migrated", commit="c7f3-0001", boundary=gap["boundary"]) | change

    def with_digest(body, digest=None):
        path = receipt.with_name(sha(json.dumps(body).encode()) + ".json")
        path.write_text(json.dumps(body))
        return ["--receipt", str(path), "--trusted-sha256", digest or sha(path.read_bytes())]

    wrong_step = json.loads(json.dumps(gap["boundary"]))
    wrong_step["from"]["step"] += 1
    wrong_sha = json.loads(json.dumps(gap["boundary"]))
    wrong_sha["to"]["events_sha256"] = "0" * 64
    swapped = {"instance": ID, "from": to, "to": frm}
    cases = [with_digest(changed(boundary=b)) for b in (wrong_step, wrong_sha, swapped, {}, [])]
    cases += [
                        with_digest(changed(boundary=gap["boundary"] | {"instance": "mig-2"})),
              with_digest(changed(decision="refused")), with_digest(changed(format="alula-migration-receipt-v2")),
              with_digest(changed(commit="")), with_digest(changed(commit=17)),
              with_digest({k: v for k, v in changed().items() if k != "commit"}),
              with_digest(changed(extra=1))]
    good = changed()
    cases += [with_digest(good, "0" * 64), with_digest(good, sha(receipt.read_bytes()) + "00"),
              ["--receipt", receipt.as_posix(), "--trusted-sha256", "zz"],
              ["--receipt", (root / "attest" / "absent.json").as_posix(), "--trusted-sha256", sha(b"")]]
    for bad in cases:
        refused, _ = evidence(*bad, rc=1)
        assert refused["status"] == "invalid", refused
        assert tree(root / "old-root") == old and tree(root / "new-root") == new
    print("PASS wrong step or digest, swapped or empty boundary, other instance, other decision, other format,",
          "bad commit, wrong or malformed digest and missing receipt: rc1 JSON, no file changed")

    # The receipt over a boundary that is no longer the truth: a changed byte in the old instance is a refusal.
    saved = (old_dir / "inst.snapshot").read_bytes()
    (old_dir / "inst.snapshot").write_bytes(saved + b" ")
    stale, _ = evidence(*host(receipt, gap), rc=1)
    moved, _ = evidence(rc=3)
    assert moved["status"] == "gap" and moved["boundary"]["from"]["snapshot_sha256"] != frm["snapshot_sha256"]
    assert moved["boundary"]["from"]["events_sha256"] == frm["events_sha256"]
    fresh, _ = evidence(*host(receipt, moved), rc=0)
    assert fresh["status"] == "attested"
    (old_dir / "inst.snapshot").write_bytes(saved)
    assert evidence(rc=3)[0] == gap
    print("PASS a changed byte moves the boundary: the old receipt is refused, the new one attests, restore returns")

    for args in ([old_dir], [old_dir, new_dir, root / "too-many"], [],
                 [old_dir, new_dir, "--receipt", receipt.as_posix()],
                 [old_dir, new_dir, "--trusted-sha256", sha(receipt.read_bytes())]):
        invalid = run([new_cli, "migration-evidence", *args], root, 2)
        assert invalid.stderr and not invalid.stdout
    assert tree(root / "old-root") == old and tree(root / "new-root") == new
    print("PASS usage: wrong count of directories and one half of the pair is rc2")

    # The same id alone is not a boundary: the old CLI has no such command, and a directory of another shape is refused.
    if old_cli != new_cli:
        run([old_cli, "migration-evidence", old_dir, new_dir], root, 2)
    bare = root / "bare-root"
    bare.mkdir()
    (bare / ".alula").mkdir()
    (bare / ".alula" / ID).mkdir()
    run([new_cli, "migration-evidence", bare / ".alula" / ID, new_dir], root, 1)
    print("PASS an unprepared directory is no side")
print("PASS migration197")
