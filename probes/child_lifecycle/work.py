"""Use the executor's actual review and merge records with a synthetic BB boundary."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

if not __debug__:
    raise SystemExit("assertions required")
here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parent / "nested185")]
from ledger import proof, digest
from managed_test import ManagedTransport
from transport import Refused


def exercise(cli, root, partial):
    from transfer import document
    fixture = ManagedTransport()
    fixture.setUp()
    bundle = fixture.root / "t.bundle"
    manifest = root / "transfer.json"

    def prepare(repo, base, candidate):
        def git(*args):
            return subprocess.check_output(["git", "-C", repo, *args])
        git("switch", "-q", "--detach", base)
        (repo / "data").write_bytes(b"first draft")
        (repo / "retained").write_bytes(b"\x00not released")
        git("rm", "deleted")
        (repo / "same").write_bytes(b"\x00same")
        git("add", "data", "retained", "same")
        git("-c", "user.name=Child", "-c", "user.email=c@example.invalid", "commit", "-qm", "source")
        source = git("rev-parse", "HEAD").decode().strip()
        git("bundle", "create", str(bundle), "HEAD")
        git("switch", "-q", "release")
        fixture.data.update(head=source, work=dict(base=base, transfer=candidate))
        manifest.write_bytes(document(fixture.data, bundle, git))
        entries = json.loads(manifest.read_bytes())["entries"]
        assert [(e["path"], e["disposition"]) for e in entries] == [
            ("added", "added"), ("data", "edited"), ("deleted", "identical"),
            ("retained", "retained"), ("same", "identical")]
        if partial == "misreported":
            manifest.write_bytes(manifest.read_bytes().replace(b'"edited"', b'"identical"'))
        return manifest

    proof(cli, root, "thr_p", "thr_review", prepare if partial else None)
    instance = root / ".alula/demo"
    receipt, = instance.glob("merge-*.json")
    obj = json.loads(receipt.read_bytes())
    event, = json.loads((root / "events.json").read_bytes())
    repo = root / "release"
    patch = subprocess.check_output(["git", "-C", repo, "diff", "--no-ext-diff", "--no-textconv",
                                     "--no-renames", "--binary", "--full-index", obj["base"], obj["head"], "--"])
    try:
        work = {k: obj[k] for k in ("instance", "artifact", "snapshot", "evidence", "base")}
        report = root / "report"
        work.update(reviewer="thr_review", branch="release", repo=str(repo), reports=[str(report)],
                    patch=digest(patch), receipt=digest(receipt.read_bytes()),
                    reviewSnapshot=event["data"]["input"][0]["text"].split()[-1])
        if partial:
            work.update(transfer=obj["head"])
            work["reports"].append(str(manifest))
            fixture.data.update(work=work)
        else:
            fixture.data.update(head=obj["head"], work=work)
        fixture.current[1] = fixture.data["head"]
        decision = fixture.root / "t.accept"
        decision.write_bytes(json.dumps(event, separators=(",", ":")).encode())
        for path in (decision, report, receipt, instance / "inst.snapshot"):
            saved = path.read_bytes()
            path.write_bytes(b"{}")
            with fixture.assertRaises((Refused, KeyError)):
                fixture.invoke("archive")
            path.write_bytes(saved)
        if partial:
            for path in (manifest, bundle):
                saved = path.read_bytes()
                path.write_bytes(b"broken")
                with fixture.assertRaises((Refused, subprocess.CalledProcessError)):
                    fixture.invoke("archive")
                path.write_bytes(saved)
            work["reports"].reverse()
            with fixture.assertRaises(Refused):
                fixture.invoke("archive")
            work["reports"].reverse()
            fixture.data["head"] = "1" * 40
            with fixture.assertRaises(ValueError):
                fixture.invoke("archive")
            fixture.data["head"] = fixture.current[1]
        assert not fixture.effects
        if partial == "misreported":
            with fixture.assertRaisesRegex(Refused, "unconfirmed transfer"):
                fixture.invoke("archive")
            assert not fixture.effects
            print("PASS reviewed but incorrect disposition refused before archive")
            return
        fixture.stopped()
        assert fixture.invoke("clean") == "clean:t"
        assert fixture.invoke("verify") == "verify:t"
        assert fixture.effects == ["archive", "stop"]
        print("PASS", "partial" if partial else "exact", "archive and stop once, cleanup verified")
    finally:
        fixture.doCleanups()


for partial in (False, True, "misreported"):
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(sys.argv[1]).resolve(strict=True), Path(tmp), partial)
