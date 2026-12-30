"""Table oracle for the 24 ordinary decisions and four recovery decisions."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def cases():
    # Columns are pending=-1, 0, 1, 2. Keep expectations independent of the fork.
    for free, row in enumerate((
        "Fault Fault Fault Fault",
        "Fault Full Full Fault",
        "Fault Idle Wake Fault",
        "Fault Idle Wake Fault",
        "Fault Idle Wake Fault",
        "Fault Fault Fault Fault",
    ), -1):
        for pending, result in enumerate(row.split(), -1):
            yield free, pending, "", result
    yield 1, 1, "verified", "Recover"
    yield 0, 1, "verified", "Full"
    yield 2, 0, "verified", "Fault"
    yield 3, 1, "unknown", "Fault"


def check(cli, root):
    def run(*args):
        return subprocess.run([cli, *args], cwd=root, capture_output=True,
                              check=True, timeout=90).stdout

    here = Path(__file__).resolve().parent
    (root / "empty").write_bytes(b"")
    items = []
    expected = []
    rejected = 0
    for n, (free, pending, repair, decision) in enumerate(cases()):
        key = f"supply-{n}"
        (root / "facts").write_text(json.dumps(dict(free=free, pending=pending, repair=repair)))
        args = ["prepare", here / "supply.alula.md", "--id", key,
                "--registry", here.parent / "nested185/registry.md", "--config", "empty",
                "--input", "facts", "--validate-input"]
        if free < 0 or pending < 0:
            failed = subprocess.run([cli, *args], cwd=root, capture_output=True, timeout=30)
            assert failed.returncode == 2 and b"invalid start input" in failed.stderr and not failed.stdout, failed
            assert not (root / ".alula" / key).exists()
            assert not (root / ".alula" / (".prepare-" + key)).exists()
            rejected += 1
            print(free, pending, repair, "Invalid", "Invalid", sep="\t")
            continue
        run(*args)
        expected.append((free, pending, repair, decision))
        artifact = (root / ".alula" / key / "artifact").read_text()
        items.append(dict(id=key, action="run", artifact=artifact))
    data = json.dumps(dict(version=1, items=items)).encode()
    (root / "plan").write_bytes(data)
    args = ("queue", "plan", "--sha256", hashlib.sha256(data).hexdigest())
    report = run(*args)
    rows = json.loads(report)["items"]
    assert len(rows) == len(expected) == 19 and rejected == 9
    for case, row, item in zip(expected, rows, items):
        assert row["id"] == item["id"] and row["artifact"] == item["artifact"]
        assert row["status"] == "completed" and row["state"] == case[3], (case, row)
        print(*case, row["state"], sep="\t")
    assert not list((root / ".alula").glob("*/inst.journal"))
    assert run(*args) == report
    print("PASS 24 + 4 supply decisions and replay without service admissions")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(Path(sys.argv[1]).resolve(strict=True), Path(work))
