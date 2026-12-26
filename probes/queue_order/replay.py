"""Reopen the same disposable BatchPlan snapshot in independent processes."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

source = Path(sys.argv[1]).resolve(strict=True)
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    binary = folder / source.name
    shutil.copy2(source, binary)
    shutil.copytree(source.parent / "machines", folder / "machines")
    jobs = [dict(key=f"k{i}", issue=False, lane="work", queued="1",
                 urgent=["urgent"], resume=["decide"], stage=["stage"],
                 started="1", resumed_at="1", base=[], held=["shared"])
            for i in range(512)]
    snapshot = folder / "pass.json"
    snapshot.write_text(json.dumps(dict(tasks=jobs, turn=0,
                                        capacity=["capacity=2", "budget=8", "decide"])))
    command = [binary, "--replay", snapshot]
    first = subprocess.check_output(command, cwd=folder, timeout=60)
    second = subprocess.check_output(command, cwd=folder, timeout=60)
    if first != second:
        raise RuntimeError("repeated snapshot changed the plan")
    plan = json.loads(first)
    if [row["key"] for row in plan["pending"]] != [job["key"] for job in jobs]:
        raise RuntimeError("equal keys changed order")
    print("PASS 512 equal keys, byte-identical plan in two processes")
