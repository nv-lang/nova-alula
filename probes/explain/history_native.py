"""Check reconstructed steps, recording coverage and exact machine bytes."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main(cli):
    fixture = Path("probes/compare/history.json").resolve()
    history = json.loads(fixture.read_bytes())
    for version in history["versions"].values():
        for item in (version, version["registry"], version["journal"]):
            item["path"] = str((fixture.parent / item["path"]).resolve())
    old = history["versions"]["old"]
    source = old["path"]
    tree = subprocess.check_output([cli, "compile", source], timeout=30).removesuffix(b"\n")
    digest = hashlib.sha256(tree).hexdigest()
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "history.json"

        def verify(code, status=None, machine=source):
            data = json.dumps(history).encode()
            path.write_bytes(data)
            result = subprocess.run(
                [cli, "explain", machine, "--history", path, "--side", "old",
                 "--step", "1", "--json"], capture_output=True, timeout=30)
            assert b"PRIVATE_STATE" not in result.stdout + result.stderr
            assert result.returncode == code, (status, result.returncode)
            assert path.read_bytes() == data
            if status:
                report = json.loads(result.stdout)
                assert report["tree_sha256"] == digest
                assert report["verification"]["status"] == status
                assert report["verification"]["proves_row"] is False

        verify(0, "not_recorded")
        verify(2, machine=history["versions"]["new"]["path"])
        events = history["events"]
        events[1]["recorded"] = {"state": "PRIVATE_STATE"}
        verify(1, "mismatch")
        events[1]["recorded"] = {"state": "Review"}
        verify(3, "partial")
        events[0]["recorded"] = {"state": "Ask"}
        verify(0, "match")
        for invalid in ("0" * 64, digest.upper(), "x", None):
            old["tree_sha256"] = invalid
            verify(2)
        old["tree_sha256"] = digest
        verify(0, "match")
        assert list(Path(work).iterdir()) == [path]
        compiled = Path(work) / "machine.alula.json"
        compiled.write_bytes(tree)
        old["sha256"] = digest
        verify(0, "match", compiled)
        compiled.write_bytes(tree + b"\n")
        old["sha256"] = hashlib.sha256(compiled.read_bytes()).hexdigest()
        verify(2, machine=compiled)
        old["tree_sha256"] = digest = old["sha256"]
        verify(0, "match", compiled)
        old["registry"]["sha256"] = "0" * 64
        verify(2, machine=compiled)
    print("PASS native history coverage, redaction and exact tree pins")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
