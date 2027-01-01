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
