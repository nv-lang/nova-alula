"""Exercise a typed service without a custom machine host or a live provider."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
REG = HERE / "registry.md"
CLI = Path(sys.argv[1]).resolve(strict=True)
DATA = dict(stage="verify", slot=0, attempt=0, wave=1, model="", effort="")


def run(root, *args, rc=0):
    p = subprocess.run([CLI, *args], cwd=root, capture_output=True, timeout=30)
    assert p.returncode == rc, (args, rc, p.returncode, p.stdout, p.stderr)
    return p.stdout


def exercise(mode, result):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "receipts").mkdir()
        grant = root / "grant.json"
        grant.write_text(json.dumps(dict(
            program=sys.executable, folder=tmp,
            argv=["-I", str(HERE / "receiver.py"), mode, str(result)],
            registry_sha256=sha256(REG.read_bytes()).hexdigest(),
            service="perform", timeout_ms=10000)))
        original = grant.read_bytes()
        pin = sha256(original).hexdigest()
        cfg = root / "executor.toml"
        cfg.write_text("typed_perform = " + json.dumps([tmp, pin]) + "\n")
        source = root / "input.json"
        source.write_text(json.dumps(DATA))
        args = ["prepare", HERE / "work.alula.md", "--id", "sample",
                "--registry", REG, "--config", cfg, "--input", source]
        ledger = root / "calls"
        run(root, *args)
        assert not ledger.exists()
        source.write_text("{}")
        cfg.write_text("")
        if mode == "grant":
            grant.write_bytes(original + b"\n")
            run(root, "resume", "sample", rc=1)
            assert not ledger.exists()
            grant.write_bytes(original)
        resume = ["resume", "sample"]
        if mode == "crash":
            with subprocess.Popen([CLI, *resume], cwd=root, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL) as child:
                try:
                    deadline = time.monotonic() + 8
                    while not (root / "committed").exists():
                        assert child.poll() is None and time.monotonic() < deadline
                        time.sleep(0.01)
                    child.kill()
                    assert child.wait(timeout=5) == -9
                finally:
                    (root / "release").touch()
                    if child.poll() is None:
                        child.kill()
        elif mode in ("lost", "bool", "wrong", "exit"):
            first = run(root, *resume, rc=3)
            assert b"unknown" in first, first
            run(root, *resume, rc=3)
        else:
            run(root, *resume)
        rows = ledger.read_text().splitlines()
        assert len(rows) == 1
        call = json.loads(rows[0])
        assert call["input"] == {k: str(v) for k,v in DATA.items()} and call["service"] == "perform", call
        key = call["key"]
        assert len(key) == 64
        if mode in ("lost", "bool", "wrong", "exit"):
            path = root / "receipts" / (key + ".json")
            for bad in [dict(key=key, response='{"result":"1","result":"255"}'),
                        dict(key="0"*64, response='{"result":"255"}'),
                        dict(key=key, response='{"result":true}'),
                        dict(key=key, response='{"result":"255","other":0}')]:
                path.write_text(json.dumps(bad))
                run(root, *resume, rc=3)
            path.write_text(json.dumps(dict(key=key, response=json.dumps(dict(result=str(result))))))
        out = run(root, *resume)
        assert out.endswith(f"finished Done\n{result}\n".encode()), out
        assert run(root, *resume) == out
        assert ledger.read_text().splitlines() == rows
        print("PASS", mode, result)


for case, value in [("ok", 0), ("grant", 16), ("ok", 255), ("lost", 255),
                    ("bool", 21), ("wrong", 25), ("exit", 255), ("crash", 255)]:
    exercise(case, value)
