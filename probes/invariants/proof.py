"""Exercise check and the independent execution path on the same machine."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve()
fixture = Path(__file__).resolve().parents[1] / "deadline"
source = (fixture / "deadline.alula.md").read_text()
registry = ["--registry", fixture / "registry.md"]


def run(cmd, *args, rc=0):
    p = subprocess.run([cli, cmd, *args], cwd=root, text=True, capture_output=True, timeout=15)
    assert p.returncode == rc, (cmd, args, p.returncode, p.stdout, p.stderr)
    return p


def check(spec, expressions, *expected, rc=0):
    code = source.replace("| interval | int |", f"| interval | {spec} |")
    code = code.replace("| interval_ms | input.interval |", "| interval_ms | 1 |")
    lines = [line for line in code.splitlines() if not line.startswith("- Invariant:")]
    lines[lines.index("## Data"):lines.index("## Data")] = [
        *("- Invariant: " + e for e in expressions), ""]
    machine.write_text("\n".join(lines) + "\n")
    tree.write_text(run("compile", machine, *registry).stdout)
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    for path in (machine, tree):
        report = run("check", path, *registry, rc=rc).stderr
        for word in expected:
            assert word in report, (expressions, word, report)
    assert before == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    machine = root / "case.alula.md"
    tree = root / "case.alula.json"
    n = "input.interval"
    guard = n + " != 0"
    division = "10 / input.interval > 0"
    check("int", [division, guard], "[0] error", "division_by_zero", 'input={"interval":0}', rc=1)
    check("int", ["0 < " + n + " && " + n + " <= 10", division], "[1] safe")
    check("int", ["(" + n + " == 0 || " + n + " > 10) || " + division], "[0] safe")
    check("int", [n + " == 0 || " + guard, division], "division_by_zero", rc=1)
    check("int", [guard, division], "[0] safe", "[1] safe")
    check("int", [guard + " && " + division], "[0] safe")
    check("int", [n + " == 0 || " + division], "[0] safe")
    check("int", [n + " + 1 > 0"], "overflow", "9223372036854775807", rc=1)
    check("int", [n + " * 1 > 0"], "[0] unproven")
    check("[]int", [n + "[1] > 0"], "type_mismatch", 'input={"interval":[]}', rc=1)
    check("map[str, int]", [n + '["missing"] > 0'], "type_mismatch", '"$dict":[]', rc=1)
    check("bool", [n, "!" + n, n], "[0] safe checked=2", "[1] safe checked=1", "[2] unreachable")
    assert not (root / ".alula").exists()
    for flag, index in [(False, 0), (True, 1)]:
        (root / "input.json").write_text(json.dumps({"interval": flag}))
        result = run("start", machine, *registry, "--config", fixture / "executor.toml",
                     "--input", "input.json", rc=1)
        assert f"input rejected: invariant {index}" in result.stderr, result
    assert not list(root.rglob("inst.journal"))
    print("PASS invariant analysis, ordered rejection, finite domain and no admission")
