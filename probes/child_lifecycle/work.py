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


def exercise(cli, root):
    proof(cli, root, "thr_p", "thr_review")
    instance = root / ".alula/demo"
    receipt, = instance.glob("merge-*.json")
    obj = json.loads(receipt.read_bytes())
    event, = json.loads((root / "events.json").read_bytes())
    repo = root / "release"
    patch = subprocess.check_output(["git", "-C", repo, "diff", "--no-ext-diff", "--no-textconv",
                                     "--no-renames", "--binary", "--full-index", obj["base"], obj["head"], "--"])
    fixture = ManagedTransport()
    fixture.setUp()
    try:
        work = {k: obj[k] for k in ("instance", "artifact", "snapshot", "evidence", "base")}
        report = root / "report"
        work.update(reviewer="thr_review", branch="release", repo=str(repo), reports=[str(report)],
                    patch=digest(patch), receipt=digest(receipt.read_bytes()),
                    reviewSnapshot=event["data"]["input"][0]["text"].split()[-1])
        fixture.data.update(head=obj["head"], work=work)
        fixture.current[1] = obj["head"]
        decision = fixture.root / "t.accept"
        decision.write_bytes(json.dumps(event, separators=(",", ":")).encode())
        for path in (decision, report, receipt, instance / "inst.snapshot"):
            saved = path.read_bytes()
            path.write_bytes(b"{}")
            with fixture.assertRaises((Refused, KeyError)):
                fixture.invoke("archive")
            path.write_bytes(saved)
        assert not fixture.effects
        fixture.stopped()
        assert fixture.invoke("clean") == "clean:t"
        assert fixture.invoke("verify") == "verify:t"
        assert fixture.effects == ["archive", "stop"]
        print("PASS executor receipt, four refusals, archive and stop once, cleanup verified")
    finally:
        fixture.doCleanups()


with tempfile.TemporaryDirectory() as tmp:
    exercise(Path(sys.argv[1]).resolve(strict=True), Path(tmp))
