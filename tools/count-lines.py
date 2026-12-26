#!/usr/bin/env python3
"""Physical lines of the package by language, before and after: the count the design 0.36 asks for (section 5).

    python3 tools/count-lines.py <before-ref> <after-ref>

Languages: Alula (`.alula.md`, `.alula.txt`, `.alula.json` is not counted: it is a product of the compiler), Nova
(`.nv`), Bash (`.sh`, `.bash`), PowerShell (`.ps1`), Python (`.py`). Every file is either the product or the build and the tests: the latter are
the files under `probes/`, `scripts/`, `tools/`, `spikes/`, `tests/`, and the files whose name says test, proof, accept,
sample or fixture. A physical line is a line of the file as it is, empty lines and comments included. The files are read
from git (`git ls-tree`, `git show`), so a ref names the tree exactly. Markdown that is not Alula (README, docs, the
registry and the journal of a host) is not a language of the count and is not shown.
"""
import subprocess
import sys

LANGUAGES = (
    ("Alula", (".alula.md", ".alula.txt")),
    ("Nova", (".nv",)),
    ("Bash", (".sh", ".bash")),
    ("PowerShell", (".ps1",)),
    ("Python", (".py",)),
)
BUILD_TEST_PREFIXES = ("probes/", "scripts/", "tools/", "spikes/", "tests/", "examples/tests/")
BUILD_TEST_WORDS = ("test", "proof", "accept", "sample", "fixture", "negative")


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def language_of(path):
    for name, suffixes in LANGUAGES:
        for suffix in suffixes:
            if path.endswith(suffix):
                return name
    return None


def is_build_or_test(path):
    lowered = path.lower()
    if lowered.startswith(BUILD_TEST_PREFIXES):
        return True
    stem = lowered.rsplit("/", 1)[-1].split(".")[0]
    return any(word in stem for word in BUILD_TEST_WORDS)


def count(ref):
    rows = {}
    # `-z`: one record per field ended by NUL; the meta and the path are parted by a tab when the git keeps it
    pairs = []
    for record in git("ls-tree", "-r", "-z", ref).split(b"\0"):
        if not record:
            continue
        if b"\t" in record:
            pairs.append(record.split(b"\t", 1))
        else:
            pairs.append((record, None))
    for n, (meta, path) in enumerate(pairs):
        if path is None:
            path = pairs[n + 1][0] if n + 1 < len(pairs) else b""
        path = path.decode("utf-8", "surrogateescape")
        if meta.split()[1] != b"blob":
            continue
        language = language_of(path)
        if language is None:
            continue
        kind = "build and tests" if is_build_or_test(path) else "product"
        lines = git("show", f"{ref}:{path}").count(b"\n")
        cell = rows.setdefault((language, kind), [0, 0])
        cell[0] += 1
        cell[1] += lines
    return rows


def main(argv):
    if len(argv) != 3:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    before, after = count(argv[1]), count(argv[2])
    print(f"| Language | Files before | Lines before | Files after | Lines after | Lines +/- |")
    print("|---|---|---|---|---|---|")
    for name, _ in LANGUAGES:
        for kind in ("product", "build and tests"):
            b = before.get((name, kind), [0, 0])
            a = after.get((name, kind), [0, 0])
            label = f"{name} ({kind})"
            print(f"| {label} | {b[0]} | {b[1]} | {a[0]} | {a[1]} | {a[1] - b[1]:+d} |")
        b = [sum(before.get((name, k), [0, 0])[i] for k in ("product", "build and tests")) for i in (0, 1)]
        a = [sum(after.get((name, k), [0, 0])[i] for k in ("product", "build and tests")) for i in (0, 1)]
        print(f"| {name} (all) | {b[0]} | {b[1]} | {a[0]} | {a[1]} | {a[1] - b[1]:+d} |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
