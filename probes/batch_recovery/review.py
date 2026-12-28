"""Linux, local SDK host. Verify that only the reviewed admissions can run."""
from pathlib import Path
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve(strict=True)


def call(*args):
    return subprocess.check_output([cli, *args], cwd=root, text=True, timeout=30).splitlines()


def image():
    return {p.name: p.read_bytes() for p in root.iterdir()}


with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    assert call("--plan") == ["error batch unavailable or busy"] and not image()
    assert call()[0] == "admitted 100"
    before = image()
    report = call("--plan")
    assert report[0].startswith("plan ") and len(report[0].split()[1]) == 64, report[:1]
    pin = report[0].split()[1]
    assert report[1:98] == [f"{i} finished" for i in range(97)]
    assert report[98:] == ["97 ready 2", "98 ready 2", "99 reconcile"]
    assert call("--plan") == report and image() == before
    for name, reason in (("revoked", "stale batch review"), ("changed", "batch manifest changed")):
        flag = root / name
        flag.touch()
        assert call("--apply", pin) == ["error " + reason]
        flag.unlink()
    assert image() == before
    journal = root / "batch.journal"
    journal.write_bytes(before[journal.name] + b"admi")
    torn = image()
    assert call("--plan") == ["error incomplete batch journal"] and image() == torn
    assert call("--apply", pin) == ["error incomplete batch journal"] and image() == torn
    journal.write_bytes(before[journal.name])
    # A receipt is available but was never authorized for ingestion by this review.
    (root / "receipt").touch()
    assert call("--plan") == report
    runners = [subprocess.Popen([cli, "--apply", pin], cwd=root, stdout=subprocess.PIPE,
                                text=True) for _ in range(2)]
    results = [p.communicate(timeout=30)[0].splitlines() for p in runners]
    assert all(p.returncode == 0 for p in runners)
    assert sorted(x[0] for x in results) in (
        ["admitted 2", "error batch unavailable or busy"],
        ["admitted 2", "error stale batch review"]), results
    after = image()
    assert call("--apply", pin) == ["error stale batch review"]
    updated = call("--plan")
    assert updated[0] != report[0] and updated[-1] == "99 reconcile"
    assert image() == after
    assert [int(line.split()[0]) for line in (root / "receiver").read_text().splitlines()] == [
        *range(97), 99, 97, 98]
    assert call()[-1] == "99 1 accepted-99"
    assert call("--apply", updated[0].split()[1]) == ["error stale batch review"]
    assert len((root / "receiver").read_text().splitlines()) == 100
    print("PASS read-only 97/2/1, scope and intent, torn tail, concurrent apply, stale review and receipt")
