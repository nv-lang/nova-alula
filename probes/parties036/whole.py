"""Exercise whole service requests through the public compiler and test runner."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = Path(sys.argv[1]).resolve()


def exercise(source, work, request, wrapper, variant):
    registry = work / "registry.md"
    machine = work / "process.alula.md"
    original = (source / machine.name).read_text(encoding="utf8")
    contract = (source / registry.name).read_text(encoding="utf8")
    registry.write_text(contract.replace(f"| process | {wrapper} |", f"| process | {variant} |"), encoding="utf8")
    shutil.copytree(source / "tests", work / "tests")

    def run(command, path, *args, reject=False):
        result = subprocess.run(
            [CLI, command, path, "--registry", registry, "--journal", HERE.parents[1] / "examples/journal.md", *args],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf8",
        )
        if (result.returncode == 0) == reject:
            raise RuntimeError(f"{command} {path}: {result.stdout}")
        return result.stdout

    pattern = rf"(- {request}:)\n\n\|[^\n]+\n\|[^\n]+\n\| [^|]+ \| (.+) \|"
    inline, count = re.subn(pattern, r"\1 \2", original)
    assert count == 2
    machine.write_text(inline, encoding="utf8")
    run("check", machine)
    assert "8 of 8 tests passed" in run("test", work)
    first, second = [work / f"{n}.alula.json" for n in (1, 2)]
    rendered = work / "roundtrip.alula.md"
    run("compile", machine, "-o", first)
    run("render", first, "-o", rendered)
    run("compile", rendered, "-o", second)
    trees = [json.loads(p.read_text(encoding="utf8")) for p in (first, second)]
    for tree in trees:
        tree.pop("title", None)
    assert trees[0] == trees[1]
    mixed = re.sub(pattern, lambda m: m[1]+" "+m[2]+m[0][len(m[1]):], original)
    duplicate = inline.replace(f"{request}: ", f"{request}: 1\n- {request}: ", 1)
    wrong_type = re.sub(pattern, r"\1 1", original)
    for wrong in (original, mixed, duplicate, wrong_type):
        machine.write_text(wrong, encoding="utf8")
        run("check", machine, reject=True)
    print("PASS", request, "8 scenarios, round trip and rejected combinations")


for case in [(HERE, "Request", "ProcessRequest", "ProcessCall"),
             (HERE / "russian-type-name", "Запрос", "ЗапросПроцесса", "Обращение")]:
    with tempfile.TemporaryDirectory() as directory:
        exercise(case[0], Path(directory), *case[1:])
