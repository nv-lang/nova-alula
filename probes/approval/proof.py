"""Linux operator approval integration. Tokens never go into the journal or arguments."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time

cli = Path(sys.argv[1]).resolve()
here = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    (root / "executor.toml").write_text('provider_review = "approval"\n')
    (root / "input.json").write_text('{"version":"candidate-7"}')

    def run(*args, rc=0):
        p = subprocess.run([cli, *args], cwd=root, capture_output=True, timeout=15)
        assert p.returncode == rc, (args, p.returncode, p.stderr)
        return p.stdout

    def begin(name, ttl="60000"):
        run("prepare", here / "release.alula.md", "--id", name, "--registry", here / "registry.md",
            "--config", "executor.toml", "--input", "input.json")
        run("callback", "issue", name, "review-1", ttl, rc=1)
        assert b"waiting review-1" in run("resume", name, rc=3)
        token = run("callback", "issue", name, "review-1", ttl).removesuffix(b"\n")
        assert token and all(token not in f.read_bytes() for f in (root / ".alula").rglob("*") if f.is_file())
        (root / name).write_bytes(token)
        return token

    def deliver(name, file, value="approve", rc=0):
        (root / "body").write_text(value)
        return run("callback", "deliver", name, "review-1", file, "body", rc=rc)

    begin("alpha")
    begin("beta")
    run("callback", "issue", "alpha", "review-1", "60000", rc=1)
    deliver("alpha", "beta", rc=1)
    deliver("alpha", "alpha", "approve!", rc=1)
    receipt = deliver("alpha", "alpha")
    assert receipt and deliver("alpha", "alpha") == receipt
    deliver("alpha", "alpha", "reject", 1)
    result = run("resume", "alpha")
    assert b"finished Approved" in result and run("resume", "alpha") == result
    assert deliver("alpha", "alpha") == receipt
    run("callback", "cancel", "beta", "review-1")
    deliver("beta", "beta", rc=1)
    assert b"finished Rejected" in run("resume", "beta")
    begin("expired", "10")
    time.sleep(.05)
    deliver("expired", "expired", rc=1)
    assert b"finished Rejected" in run("resume", "expired")
    begin("negative")
    deliver("negative", "negative", "reject")
    assert b"finished Rejected" in run("resume", "negative")
    print("PASS open-only issue, token isolation, replay, conflict, cancel, expiry, negative and positive decisions")
