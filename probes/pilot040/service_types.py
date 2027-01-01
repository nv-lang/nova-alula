"""Service types come from the selected registry entry in either Parties layout."""
from pathlib import Path
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve(strict=True)
here = Path(__file__).resolve().parent
binding = here / "thread-log.alula.md"
registry = here / "process-registry.md"
source = binding.read_text(encoding="utf-8")
host = registry.read_text(encoding="utf-8")
types = host.split("## Types\n\n")[1].split("## Services")[0]


def run(*args, reject=False):
    p = subprocess.run([cli, *args], capture_output=True, timeout=60)
    assert p.returncode == (1 if reject else 0), (args, p.stderr[:500])
    return p.stderr


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    md = root / "machine.alula.md"
    tree = root / "machine.alula.json"
    assert "ProcessRequest enum" not in source and "ProcessResult enum" not in source
    run("compile", binding, "--registry", registry, "-o", tree)
    legacy = source.replace("name | kind | id", "name | id | kind").replace(
        "shell | service | process", "shell | process | service")
    for layout in (source, legacy):
        explicit = layout.replace("## Input", "## Types\n\n" + types + "## Input")
        for text in (layout, explicit):
            md.write_text(text, encoding="utf-8")
            out = root / "copy.alula.json"
            run("compile", md, "--registry", registry, "-o", out, "--force")
            assert tree.read_bytes() == out.read_bytes()
        for change in ("grant str", "code int"):
            md.write_text(explicit.replace(change, change.split()[0] + " bool"), encoding="utf-8")
            assert b"services[process].types." in run("check", md, "--registry", registry, reject=True)
    run("check", binding, reject=True)
    print("PASS both layouts, identical explicit contracts, conflicting input/result and missing registry refused")

    extra = root / "extra.md"
    extra.write_text(host.replace("ProcessRequest enum", "Unused { x int }\nProcessRequest enum")
                     + "| unused | Unused | str |\n", encoding="utf-8")
    run("compile", binding, "--registry", extra, "-o", out, "--force")
    assert tree.read_bytes() == out.read_bytes()
    print("PASS unrelated registry types stay outside the tree")

    nested = root / "nested.md"
    nested.write_text(host.replace("ProcessRequest enum", "Detail { x int }\nCustomRequest enum")
                      .replace("ProcessResult enum", "  | Other { detail Detail }\nProcessResult enum")
                      .replace("| process | ProcessRequest |", "| custom | CustomRequest |"), encoding="utf-8")
    md.write_text(source.replace("| service | process |", "| service | custom |")
                  .replace("ProcessRequest.RunIt", "CustomRequest.RunIt"), encoding="utf-8")
    run("compile", md, "--registry", nested, "-o", out, "--force")
    assert b"standard:Detail" in out.read_bytes()
    print("PASS custom service imports a nested record from a second request variant")

    for lang in ("en", "ru"):
        run("render", tree, "--language", lang, "--registry", registry, "-o", md, "--force")
        rendered = md.read_text(encoding="utf-8")
        assert "RunIt {" in rendered and "ProcessResult" not in rendered, rendered[:800]
        run("compile", md, "--registry", registry, "-o", out, "--force")
        assert tree.read_bytes() == out.read_bytes(), lang
    run("render", tree, "--language", "en", "-o", md, "--force")
    assert "ProcessResult enum" in md.read_text(encoding="utf-8")
    print("PASS bilingual registry round trip and standalone type preservation")

    drift = root / "drift.md"
    drift.write_text(host.replace("code int", "code bool"), encoding="utf-8")
    run("render", tree, "--registry", drift, "--language", "en", "-o", md, "--force")
    assert "code int" in md.read_text(encoding="utf-8")
    run("check", md, "--registry", drift, reject=True)
    print("PASS a changed registry cannot silently rewrite the frozen contract")

    plan = here.parent / "check_plan"
    reg = plan / "registry.md"
    run("compile", plan / "check_plan.alula.md", "--registry", reg, "-o", tree, "--force")
    run("render", tree, "--registry", reg, "--language", "en", "-o", md, "--force")
    rendered = md.read_text(encoding="utf-8")
    assert "outcome ProcessResult" in rendered and "ProcessResult enum" not in rendered
    run("compile", md, "--registry", reg, "-o", out, "--force")
    assert tree.read_bytes() == out.read_bytes()
    print("PASS CheckPlan keeps local records referring to imported service types")
