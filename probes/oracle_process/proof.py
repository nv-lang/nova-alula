"""Run Oracle's standalone conformance test through Alula's Process side."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

cli, oracle, checkout = (Path(arg).resolve(strict=True) for arg in sys.argv[1:])
fixture = Path(__file__).resolve().parents[1] / "process036"
command = [str(oracle), "test", "--full",
           "spec_tests/conformance/standalone/stdout_hello.nv",
           "--toolchain", "clang", "--jobs", "1", "--timeout", "120"]
env = {key: value for key, value in os.environ.items()
       if key in {"PATH", "SystemRoot", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR",
                  "USERPROFILE", "HOME", "INCLUDE", "LIB", "LIBPATH",
                  "NOVA_CLANG", "NOVA_GC_LIB_DIR", "NOVA_STD_PATH",
                  "NOVA_RT_DIR", "NOVA_CG_INCLUDE", "NOVA_VCVARS", "COMSPEC",
                  "SYSTEMDRIVE", "WINDIR", "PROGRAMFILES", "PROGRAMFILES(X86)",
                  "PROGRAMW6432", "PROCESSOR_ARCHITECTURE", "PATHEXT"}}

with tempfile.TemporaryDirectory(prefix="alula-oracle-") as tmp:
    root = Path(tmp)
    marker = root / "launches"
    wrapper = root / "invoke.py"
    wrapper.write_text(
        "from pathlib import Path\nimport subprocess\n"
        f"with Path({str(marker)!r}).open('ab') as stream: stream.write(b'x')\n"
        f"result = subprocess.run({command!r}, env={env!r}, capture_output=True)\n"
        "import sys\n"
        "sys.stdout.buffer.write(result.stdout + result.stderr)\n"
        "print(f'ORACLE_EXIT={result.returncode}')\n"
        "raise SystemExit(result.returncode)\n",
        encoding="utf-8",
    )
    request = dict(program=Path(sys.executable).as_posix(), folder=checkout.as_posix(),
                   argv=["-I", wrapper.as_posix()], stdin="")
    raw = json.dumps(dict(request, lifetime="foreground")).encode()
    (root / "grant.json").write_bytes(raw)
    (root / "input.json").write_text(json.dumps(request), encoding="utf-8")
    (root / "executor.toml").write_text(
        f'authority = "{root.as_posix()}"\n'
        f'grant_sha256 = "{hashlib.sha256(raw).hexdigest()}"\n'
        'timeout_ms = 115000\nstdout_limit = 65536\nstderr_limit = 1024\n',
        encoding="utf-8",
    )
    def run(*args):
        return subprocess.check_output([cli, *args], cwd=root, timeout=130)

    output = run("start", fixture / "process.alula.md", "--registry",
                 fixture / "registry.md", "--config", "executor.toml", "--input", "input.json")
    lines = output.splitlines()
    if len(lines) != 3 or not lines[0].startswith(b"instance ") or lines[1] != b"finished Done":
        raise RuntimeError(output)
    oracle_log = bytes.fromhex(lines[2].decode("ascii"))
    if any(marker not in oracle_log for marker in (b"PASS", b"stdout_hello", b"FAIL: 0", b"ORACLE_EXIT=0")):
        raise RuntimeError(oracle_log.decode(errors="replace"))
    if run("resume", lines[0].split()[1].decode("ascii")) != output or marker.read_bytes() != b"x":
        raise RuntimeError("resume failed to replay without launching twice")
    print("PASS Oracle stdout_hello through Process and byte-identical resume")
