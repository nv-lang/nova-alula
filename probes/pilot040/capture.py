"""Pilot 3, 7, 8. Count actual effects independently of the executor journal."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from process import build, inventory

DOUBLE = r"""
#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv) {
    if (argc != 5) return 99;
    FILE *f = fopen(argv[1], "ab");
    if (!f || fputc('x', f) == EOF || fclose(f)) return 98;
    for (int i=0; i<atoi(argv[2]); i++) putchar('a');
    for (int i=0; i<atoi(argv[3]); i++) fputc('b', stderr);
    return atoi(argv[4]);
}
"""


def verify(root, cli):
    repo = build(root)
    original = inventory(repo)
    exe = root / "double"
    subprocess.run(["cc", "-x", "c", "-", "-o", exe], input=DOUBLE.encode(), check=True, timeout=30)

    def run(folder, *args):
        p = subprocess.run([cli, *args], cwd=folder, capture_output=True, timeout=180)
        assert p.returncode == 0, (args, p.stderr, p.stdout[:200])
        return p.stdout

    for name, n, m, code in [("warn", 12, 7, 0), ("exact", 64, 32, 0),
                              ("out", 65, 7, 0), ("err", 12, 33, 0),
                              ("both", 65, 33, 0), ("exit", 12, 7, 255)]:
        marker = root / (name + ".marker")
        dest = root / name
        grant = dict(program=str(exe), argv=[str(marker), str(n), str(m), str(code)], stdin="")
        profile = root / "profile.json"
        profile.write_text(json.dumps(dict(version=2, folder=str(repo), grants={"one": grant},
            checks=["one", "one"], plan_id=name, limits=dict(timeout_ms=30000, stdout_limit=64, stderr_limit=32))))
        run(root, "pack-checks", profile, dest)
        run(dest, "prepare", "check_plan.alula.md", "--id", "plan", "--registry", "registry.md",
            "--config", "executor.toml", "--input", "input.json")
        assert not marker.exists()
        answer = run(dest, "resume", "plan")
        lines = answer.splitlines()
        ok = code == 0 and n <= 64 and m <= 32
        count = 2 if ok else 1
        assert lines[1] == (b"finished Passed" if ok else b"finished Failed"), lines[:2]
        results = json.loads(lines[2])["fields"]["results"]
        assert len(results) == count
        for result in results:
            outcome = result["fields"]["outcome"]
            assert outcome["name"] == "Completed"
            got = outcome["fields"]
            assert got == dict(code=code, stdout_total=n, stderr_total=m,
                stdout_hex=(b"a"*min(n, 64)).hex(), stderr_hex=(b"b"*min(m, 32)).hex(),
                stdout_truncated=n>64, stderr_truncated=m>32), got
        journal = dest / ".alula/plan/inst.journal"
        before = journal.read_bytes()
        assert before.count(b"admit process-") == count and marker.read_bytes() == b"x"*count
        assert run(dest, "resume", "plan") == answer
        assert journal.read_bytes() == before and marker.read_bytes() == b"x"*count
        assert inventory(repo) == original
        print("PASS", name, count, "effects, replay 0", flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        sys.exit("python3 -IB capture.py CLI")
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp), Path(sys.argv[1]).resolve(strict=True))
