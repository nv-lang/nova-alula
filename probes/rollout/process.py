"""Lost Process result and rollback with two immutable machine revisions."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def proof(driver, cli, root):
    fixture = Path(__file__).resolve().parents[1] / "process036"
    registry = fixture / "registry.md"
    original = (fixture / "process.alula.md").read_text()
    machines = {}
    config = root / "executor.toml"
    request = dict(program="/usr/bin/python3", folder=str(root), stdin="",
                   argv=["-c", "open('receiver','a').write('x'); print('done')"])
    grant = root / "grant.json"
    grant.write_text(json.dumps(dict(request, lifetime="foreground")))
    config.write_text(f'authority = "{root}"\ngrant_sha256 = "{sha(grant)}"\n'
                      'timeout_ms = 5000\nstdout_limit = 1024\nstderr_limit = 512\n')
    body = root / "input.json"
    body.write_text(json.dumps(request))
    pins = []
    for version in (1, 2):
        path = root / f"version{version}.alula.md"
        path.write_text(original.replace("- revision: 1", f"- revision: {version}"))
        artifact = sha(path) + sha(registry)
        machines[artifact] = path
        pins.extend([artifact, sha(config)])
    assert len(machines) == 2

    def run(*args):
        return subprocess.check_output(args, cwd=root, text=True, timeout=15)

    def deploy(percent, previous):
        value = run(driver, "change", percent, previous, "-", "-", *pins)
        assert value.startswith("revision "), value
        return value.split()[1]

    def execute(key, percent, revision, expected, replay):
        value = run(driver, "open", percent, revision, key, sha(body), *pins)
        assert value.split() == ["assigned", expected, replay], value
        path = machines[expected]
        run(cli, "prepare", path, "--id", key, "--registry", registry,
            "--config", config, "--input", body)
        return run(cli, "resume", key)

    first = deploy("10000", "")
    result = execute("first", "10000", first, pins[2], "false")
    assert "finished Done" in result, result
    second = deploy("0", first)
    assert execute("first", "0", second, pins[2], "true") == result
    assert (root / "receiver").read_text() == "x"
    assert "finished Done" in execute("second", "0", second, pins[0], "false")
    assert (root / "receiver").read_text() == "xx"
    print("PASS Process rollback, one receiver call per instance")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        proof(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(directory))
