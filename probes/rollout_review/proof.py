"""Native replay + progress + rollout CAS on a private test policy."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

host, cli = (Path(s).resolve() for s in sys.argv[1:])
root = Path(__file__).resolve().parents[2]
history = root / "probes/compare/history.json"
doc = json.loads(history.read_bytes())


def package(work, key):
    version = doc["versions"][key]
    directory = work / key
    directory.mkdir()
    machine = directory / Path(version["path"]).name
    for path, pin in [(machine, version), (directory / "registry.md", version["registry"]),
                      (directory / "journal.md", version["journal"])]:
        data = (history.parent / pin["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != pin["sha256"]:
            raise ValueError(f"history pin mismatch for {key}/{path.name}")
        path.write_bytes(data)
    return machine


def run(*args, cwd):
    return subprocess.run(args, cwd=cwd, timeout=90, check=True,
                          stdout=subprocess.PIPE, text=True).stdout.strip()


with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    old, new = package(work, "old"), package(work, "new")
    snap, event = work / "snapshot.json", work / "event.json"
    state = doc["initial"]
    for entry in doc["events"][:2]:
        snap.write_text(json.dumps(state))
        event.write_text(json.dumps(entry["event"]))
        state = json.loads(run(cli, "inspect", new, snap, event, "--json", cwd=work))["after"]
    scenario = work / "progress.json"
    scenario.write_text(json.dumps({"start": state, "accept": ["Accepted"],
        "events": [{"label": "accept", "event": doc["events"][-1]["event"]}]}))

    def check(name, candidate, record, model, expected):
        store = work / name
        store.mkdir()
        result = run(host, old, candidate, record, model, cwd=store)
        assert result.startswith(expected), (name, result)
        if expected.startswith("denied"):
            assert not list(store.iterdir()), name
        print(name, result)

    check("changed", new, history, scenario, "accepted divergent=true")
    registry = new.parent / "registry.md"
    original = registry.read_bytes()
    registry.write_bytes(original + b"\n")
    check("drift", new, history, scenario, "denied verification used a different machine, registry or journal")
    registry.write_bytes(original)
    check("cycle", new, history, root / "probes/verify/retry-progress.json",
          "denied candidate progress")
    for v in doc["versions"].values():
        for key in ("registry", "journal"):
            v[key]["path"] = str((history.parent / v[key]["path"]).resolve())
    doc["versions"]["new"] = doc["versions"]["old"]
    copy = work / "history.json"
    copy.write_text(json.dumps(doc))
    check("same", old, copy, scenario, "accepted divergent=false")
    doc["recorded_steps"] = len(doc["events"]) + 1
    copy.write_text(json.dumps(doc))
    check("partial", old, copy, scenario, "denied rollout requires complete replay")
