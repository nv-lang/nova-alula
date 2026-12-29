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
    check("int", [n + " * 1 > 0"], "[0] safe")
    # ranges: a sum, a difference, a product and a remainder inside the type are proof; at the ends of the type they are not
    check("int", [n + " % 3 == 0", n + " / " + n + " == 1"], "[0] safe", "[1] error", "division_by_zero", rc=1)
    check("int>=1", [n + " / " + n + " == 1", n + " % 3 == 0"], "[0] safe", "[1] safe")
    check("int", [n + " >= 0 && " + n + " <= 5", n + " - 10 < 0"], "[0] safe", "[1] safe")
    check("int", [n + " >= 0", n + " - 1 > 0"], "[0] safe", "[1] safe")
    check("int", [n + " >= 0", n + " + 1 > 0"], "[0] safe", "[1] error", "overflow", "9223372036854775807", rc=1)
    check("int", [n + " < 0", "0 - " + n + " > 0"], "[1] error", "overflow", "-9223372036854775808", rc=1)
    check("int", [n + " >= -5 && " + n + " <= 5", n + " * " + n + " * " + n + " > 0"], "[0] safe", "[1] safe")
    check("int", [n + " * " + n + " * " + n + " > 0"], "overflow", rc=1)
    check("int", [n + " > 0 && " + n + " <= 100", "-" + n + " * 2 < 0", "10 % " + n + " == 0"], "[0] safe", "[1] safe", "[2] safe")
    check("int", [n + " >= 0", "-" + n + " <= 0"], "[0] safe", "[1] safe")
    check("int", [n + " > 0", n + " / -1 < 0"], "[0] safe", "[1] safe")
    check("int", [n + " != 0", n + " / -1 >= 0"], "[0] safe", "[1] error", "overflow", rc=1)
    check("int", [n + " <= -1 || " + n + " >= 1", "10 / " + n + " > 0"], "[0] safe", "[1] safe")
    # the square root of the type: the last value whose square fits and the first one that does not
    check("int", [n + " >= 0 && " + n + " <= 3037000499", n + " * " + n + " > 0"], "[0] safe", "[1] safe")
    check("int", [n + " >= 0 && " + n + " <= 3037000500", n + " * " + n + " > 0"], "[1] error", "overflow",
          'input={"interval":3037000500}', rc=1)
    # a remainder is a range with a hole the samples may miss: not a proof (n = 15 is the counterexample)
    check("int", [n + " >= 9 && " + n + " <= 98", "10 / ((" + n + " + 10) % 7 - 4) > 0"], "[0] safe", "[1] unproven")
    # a preceding condition moves a divisor away from zero, or does not
    check("int", [n + " >= 2 && " + n + " <= 100", "10 / (" + n + " * 2 - 2) == 0"], "[0] safe", "[1] safe")
    check("int", [n + " >= 1 && " + n + " <= 100", "10 / (" + n + " * 2 - 2) == 0"], "[1] error",
          "division_by_zero", 'input={"interval":1}', rc=1)
    check("int", [n + " == 5", "10 / (" + n + " - 5) > 0"], "[1] error", "division_by_zero", rc=1)
    check("int", [n + " == 5", "10 / (" + n + " - 4) > 0"], "[1] safe")
    # a negative slope turns the other side over: `-n < 40` keeps `n > -40` (17 is the counterexample), `-n < -20` keeps `n > 20`
    check("int", [n + " >= 0 && " + n + " <= 100", "-" + n + " < 40", "10 / (2 * " + n + " - 34) > 0"],
          "[0] safe", "[1] safe", "[2] unproven")
    check("int", [n + " >= 0 && " + n + " <= 100", "-" + n + " < -20", "10 / (2 * " + n + " - 34) > 0"],
          "[0] safe", "[1] safe", "[2] safe")
    check("int", [n + " >= 0 && " + n + " <= 100", "20 - " + n + " >= 3", "10 / (" + n + " - 17) > 0"],
          "[0] safe", "[1] safe", "[2] error", "division_by_zero", 'input={"interval":17}', rc=1)
    check("int", [n + " >= 0 && " + n + " <= 100", "20 - " + n + " >= 4", "10 / (" + n + " - 17) > 0"],
          "[0] safe", "[1] safe", "[2] safe")
    # x = 17 is a zero of the divisor that the samples miss; a negative constant turns over together with the range
    check("int", [n + " == 17", "40 - " + n + " < 40", "10 / (2 * " + n + " - 34) > 0"], "division_by_zero", rc=1)
    check("int", [n + " >= 0 && " + n + " <= 100", "-(" + n + " + 10) >= -31", "10 / (" + n + " - 21) > 0"],
          "[0] safe", "[1] safe", "[2] error", "division_by_zero", 'input={"interval":21}', rc=1)
    check("int", [n + " >= 0 && " + n + " <= 100", "-(" + n + " + 10) >= -30", "10 / (" + n + " - 21) > 0"],
          "[0] safe", "[1] safe", "[2] safe")
    check("int", ["0 < " + n + " && " + n + " <= 10", "10 / (" + n + " * 2) > 0"], "[0] safe", "[1] safe")
    # the short circuit guards the second part of a true `and` and of a false `or`; the other side of it is not a guard
    check("int", ["(" + n + " != 0 && 10 / " + n + " > 0) || " + n + " == 0"], "[0] safe")
    check("int", ["!(" + n + " != 0 && 10 / " + n + " > 0)"], "[0] safe")
    check("int", ["(" + n + " == 0 || " + n + " > 10) && (" + n + " == 0 || 10 / " + n + " > 0)"], "[0] safe")
    check("int", ["(" + n + " == 0 || " + n + " > 10) && (10 / " + n + " > 0 || " + n + " == 0)"], "division_by_zero", rc=1)
    check("int", ["10 / " + n + " > 0 || " + n + " == 0 || " + n + " == 5"], "division_by_zero", rc=1)
    # a condition no sampled input reaches is not a proof
    check("int", [n + " == 0 && " + n + " == 1", "10 / " + n + " > 0"], "[0] safe", "[1] unproven (not reached)")
    check("int", [n + " + 1"], "type_mismatch", rc=1)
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


    # small ranges of both signs, every operation: the proof agrees with the division of every value of the range
    def quotient(a, b):
        q = abs(a) // abs(b)
        return q if (a < 0) == (b < 0) else -q

    def faults(op, c, lo, hi):
        bad = []
        for x in range(lo, hi + 1):
            if op in "+-*":
                d = c + x if op == "+" else c - x if op == "-" else c * x
            elif x == 0:
                d = 0
            else:
                d = quotient(c, x) if op == "/" else c - quotient(c, x) * x
            if d == 0:
                bad.append(x)
        return bad
    for op in "+-*/%":
        for c in (7, -7):
            for lo, hi in [(-3, 0), (1, 3), (-3, 3), (-3, -1), (0, 4), (-7, 7), (-8, -6), (6, 8), (-10, -7), (7, 10), (-1, 1), (0, 0)]:
                guard = n + f" >= {lo} && " + n + f" <= {hi}"
                divisor = f"({c} {op} {n})"
                if faults(op, c, lo, hi):
                    # the first sampled value of the hole is the counterexample
                    check("int", [guard, f"10 / {divisor} == 0"], "[0] safe", "[1] error", rc=1)
                else:
                    check("int", [guard, f"10 / {divisor} == 0"], "[0] safe", "[1] safe")
    print("PASS invariant analysis, ordered rejection, finite domain and no admission")
