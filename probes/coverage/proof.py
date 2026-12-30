"""Check structured verdicts using mutations of two shipped machines."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve(strict=True)
examples = Path(__file__).resolve().parents[2] / "examples"


def trial(directory, source, state, status, missing=""):
    machine = directory / "case.alula.md"
    machine.write_text(source, encoding="utf-8")
    args = [cli, "coverage", machine, "--json"]
    result = subprocess.run(args, cwd=directory, capture_output=True, timeout=30)
    assert result.returncode == {"verified": 0, "violation": 1, "unproven": 3}[status], result
    data = json.loads(result.stdout)
    assert data["status"] == status, data
    assert any(row["state"] == state and row["status"] == status
               and missing in row["detail"] for row in data["checks"]), data
    assert result.stdout == subprocess.run(args, cwd=directory, capture_output=True,
                                           timeout=30).stdout
    print("PASS", state, status, missing)


with tempfile.TemporaryDirectory() as tmp:
    directory = Path(tmp)
    for name in ("registry.md", "journal.md"):
        if (examples / name).exists():
            (directory / name).write_bytes((examples / name).read_bytes())
    verdict = (examples / "verdict.alula.md").read_text(encoding="utf-8")
    extended = verdict.replace("  | Unsure\n", "  | Unsure\n  | NeedFile\n")
    trial(directory, verdict, "Judge", "verified")
    trial(directory, extended, "Judge", "violation", "NeedFile")
    repaired = extended.replace("| response: Unsure |",
                                "| response: NeedFile | | | Doubt |\n| response: Unsure |")
    trial(directory, repaired, "Judge", "verified")
    router = (examples / "router.alula.md").read_text(encoding="utf-8")
    trial(directory, router, "Pick", "verified")
    trial(directory, router.replace("Mode enum A | B", "Mode enum A | B | Extra"),
          "Pick", "violation", "Extra")
    partial = "\n".join(line for line in router.splitlines() if not line.startswith("| else |"))
    gap = partial.replace("size < 100", "size > 10")
    trial(directory, gap, "Measure", "violation", "size = 10")
    trial(directory, gap.replace("size > 10", "size >= 10"), "Measure", "verified")
    trial(directory, gap.replace("size > 10", "10 <= size"), "Measure", "verified")
    trial(directory, gap.replace("size > 10", "size != 10"), "Measure", "violation", "size = 10")
    trial(directory, gap.replace("size < 10", "size < 9223372036854775807")
          .replace("size > 10", "size > 9223372036854775807"),
          "Measure", "violation", "size = 9223372036854775807")
    trial(directory, gap.replace("size > 10", "size > 10 && size < 20"), "Measure", "unproven")
