"""Compare tracked probe dependencies against the release lock on both platforms."""
import sys
import tomllib
from pathlib import Path


def packages(path):
    with Path(path).open("rb") as lock:
        rows = tomllib.load(lock)["package"]
        result = {pkg["name"]: pkg for pkg in rows}
        if not result or len(result) != len(rows):
            raise ValueError(f"{path}: empty or duplicate package list")
        return result


if len(sys.argv) < 2:
    sys.exit("No probe locks")

fields = ("source", "git", "commit")
release = packages("nova.lock.toml")
failed = False
for path in sys.argv[1:]:
    try:
        probe = packages(path)
    except (OSError, ValueError, KeyError) as error:
        print(f"FAIL {path}: {error}")
        failed = True
        continue
    matches = True
    for name, package in release.items():
        expected = tuple(package[field] for field in fields)
        candidate = probe.get(name, {})
        actual = tuple(candidate.get(field) for field in fields)
        if actual != expected:
            print(f"FAIL {path}: {name} {fields}: {actual!r}, expected {expected!r}")
            matches = False
            failed = True
        # Transitive git entries may omit the registry version.
        if "version" in package and "version" in candidate and candidate["version"] != package["version"]:
            print(f"FAIL {path}: {name} version {candidate['version']!r}, expected {package['version']!r}")
            matches = False
            failed = True
    if matches:
        print(f"PASS {path}: {', '.join(release)} pins match nova.lock.toml")
sys.exit(failed)
