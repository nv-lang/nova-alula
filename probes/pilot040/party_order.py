"""Both header orders must compile identically and render kind before id."""
from pathlib import Path
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve(strict=True)
echo = Path(__file__).resolve().parents[2] / "examples/echo.alula.md"


def run(*args, reject=False):
    p = subprocess.run([cli, *args], capture_output=True, timeout=60)
    assert (p.returncode == 1 if reject else p.returncode == 0), (args, p.stderr[:500])


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    here = Path(__file__).resolve().parent
    binding = here / "thread-log.alula.md"
    registry = here / "process-registry.md"
    run("check", binding, "--registry", registry)
    source = binding.read_text(encoding="utf-8")
    row = next(line for line in source.splitlines() if line.startswith("| shell | service | process |"))
    conflict = root / "conflict.alula.md"
    conflict.write_text(source.replace(row, row + "\n| observer | free_input | process | — | — | — | close | — |"), encoding="utf-8")
    result = subprocess.run([cli, "check", conflict, "--registry", registry], capture_output=True, timeout=60)
    assert result.returncode == 1 and b"the id process is used by two parties" in result.stderr, result.stderr[:500]
    print("PASS local name, explicit service, cross-kind ID conflict rejected")
    for name in ("registry.md", "journal.md"):
        (root / name).write_bytes(echo.with_name(name).read_bytes())
    tree = root / "echo.alula.json"
    run("compile", echo, "-o", tree)
    for lang, header in [("en", "| name | kind | id |"), ("ru", "| имя | вид | идентификатор |")]:
        md = root / f"{lang}.alula.md"
        run("render", tree, "--language", lang, "-o", md)
        lines = md.read_text(encoding="utf-8").splitlines()
        pos = next(i for i, line in enumerate(lines) if line.startswith(header))
        modern = root / f"{lang}-modern.json"
        run("compile", md, "-o", modern)
        for i in (pos, pos + 2):
            cells = lines[i].split("|")
            cells[2], cells[3] = cells[3], cells[2]
            lines[i] = "|".join(cells)
        md.write_text("\n".join(lines) + "\n", encoding="utf-8")
        old = root / f"{lang}-old.json"
        run("compile", md, "-o", old)
        assert modern.read_bytes() == old.read_bytes()
        cells = lines[pos].split("|")
        cells[2] = cells[3]
        lines[pos] = "|".join(cells)
        md.write_text("\n".join(lines) + "\n", encoding="utf-8")
        run("check", md, reject=True)
        print(lang, "PASS canonical order, byte-identical legacy tree, duplicate header rejected")
