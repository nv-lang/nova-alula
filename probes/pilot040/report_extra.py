"""Independent extra checks of ReadOutput on the same machine. Local files only.

Each case uses its own temporary directory, its own fixture program and a launch
counter that the program appends to. Nothing here imports read_output.py.
"""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

cli = Path(sys.argv[1]).resolve(strict=True)
tracer = shutil.which("strace")
assert tracer, "strace required"
here = Path(__file__).resolve().parent
machine = here / "read-output.alula.md"
registry = here / "process-registry.md"
expected = "ok №1 ✓"
GOOD = json.dumps({"output": expected}, ensure_ascii=False, separators=(",", ":"))

# MODE selects the behaviour; every start appends one line to ../calls.
# The report body comes from ../report.bin, so the fixture never embeds it.
PROGRAM = '''#!/usr/bin/python3 -I
import os, sys, time
from pathlib import Path
mode = os.environ["MODE"]
with open("../calls", "a") as f:
    f.write(mode + "\\n")
good = open("../report.bin", "rb").read()
if mode == "lost":
    Path("../effect").write_text("done")
    for _ in range(600):
        if Path("../release").exists():
            break
        time.sleep(0.05)
    Path("../finished").write_text("left")
if mode.startswith("code"):
    sys.stdout.buffer.write(good)
    sys.exit(int(mode[4:]))
if mode.startswith("err"):
    sys.stderr.write("e" * int(mode[3:]))
sys.stdout.buffer.write(good)
'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def case(mode, grant_key="read", grant_for_other=False, report=None, limit=1024):
    """Start once, then resume once. Returns a dict with everything observed."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        env = dict(PATH="/usr/bin:/bin", HOME=tmp, GIT_CONFIG_NOSYSTEM="1")
        if "LD_LIBRARY_PATH" in os.environ:
            env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
        repo = root / "repo"
        program = root / "fixture"
        program.write_text(PROGRAM)
        program.chmod(0o700)
        other = root / "other"
        other.write_text("#!/usr/bin/python3 -I\nimport sys\nsys.exit(99)\n")
        other.chmod(0o700)
        calls = root / "calls"
        (root / "report.bin").write_bytes(report if report is not None else GOOD.encode())
        pinned = other if grant_for_other else program

        def run(*cmd, rc=None):
            p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, timeout=60)
            if rc is not None:
                assert p.returncode == rc, (cmd[1:3], p.returncode, p.stdout[:200], p.stderr[:500])
            return p

        def traced(*args):
            trace = root / "trace"
            p = run(tracer, "-qq", "-f", "-e", "trace=execve,execveat", "-o", trace, cli, *args)
            launches = [line for line in trace.read_text().splitlines()
                        if "execve(" in line or "execveat(" in line]
            assert launches and f'execve("{cli}",' in launches[0], launches
            mine = launches[1:]
            if args[0] == "resume" or grant_for_other or grant_key != "read":
                assert not mine, launches
            else:
                assert len(mine) == 1, launches
            count = lambda path: sum(f'execve("{path}",' in line for line in mine)
            counter = calls.read_text().splitlines() if calls.exists() else []
            return p, count(program), count(other), counter

        run("git", "init", "-q", repo, rc=0)
        run("git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@e.org",
            "commit", "-q", "--allow-empty", "-m", "base", rc=0)
        pin = run(cli, "snapshot-id", repo, pinned, rc=0).stdout.decode().strip()
        grant = dict(program=str(pinned), folder=str(repo), lifetime="foreground", stdin="", argv=[],
                     program_sha256=sha(pinned.read_bytes()), snapshot_id=pin,
                     env={"set": {"PATH": "/usr/bin:/bin", "MODE": mode}})
        data = json.dumps(dict(version=1, grants={grant_key: grant})).encode()
        (root / "grant.json").write_bytes(data)
        (root / "executor.toml").write_text(
            f'authority = "{tmp}"\ngrant_sha256 = "{sha(data)}"\n'
            f'timeout_ms = 5000\nstdout_limit = 4096\nstderr_limit = {limit}\n')
        (root / "input.json").write_text(json.dumps(dict(program=str(program), folder=str(repo),
            argv=[], expected=expected), ensure_ascii=False))
        if mode == "lost":
            p = subprocess.Popen([str(cli), "start", str(machine), "--registry", str(registry),
                                  "--config", "executor.toml", "--input", "input.json"],
                                 cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            for _ in range(600):
                if (root / "effect").exists() or p.poll() is not None:
                    break
                time.sleep(0.05)
            effect = (root / "effect").exists()
            try:
                p.kill()
            finally:
                (root / "release").write_text("go")
            out, err = p.communicate(timeout=60)
            for _ in range(600):
                if (root / "finished").exists():
                    break
                time.sleep(0.05)
            assert (root / "finished").exists(), "fixture did not leave its wait"
            p = subprocess.CompletedProcess(p.args, p.returncode, out, err)
            mine = theirs = 0
            counter = calls.read_text().splitlines() if calls.exists() else []
            assert effect and counter == ["lost"], (effect, counter)
        else:
            p, mine, theirs, counter = traced("start", machine, "--registry", registry, "--config",
                                              "executor.toml", "--input", "input.json")
        seen = dict(rc=p.returncode, out=p.stdout.decode(errors="replace"),
                    err=p.stderr.decode(errors="replace"), mine=mine, theirs=theirs, counter=counter)
        lines = seen["out"].splitlines()
        if lines and lines[0].startswith("instance "):
            journal = root / ".alula" / lines[0].split()[1] / "inst.journal"
            seen["journal"] = journal.read_bytes() if journal.exists() else b""
            p, mine, theirs, counter = traced("resume", lines[0].split()[1])
            assert journal.read_bytes() == seen["journal"] and counter == seen["counter"]
            seen.update(resume_rc=p.returncode, resume_out=p.stdout.decode(errors="replace"),
                        resume_err=p.stderr.decode(errors="replace"), resume_mine=mine,
                        resume_theirs=theirs, counter=counter)
            p, _, _, counter = traced("resume", lines[0].split()[1])
            assert journal.read_bytes() == seen["journal"] and counter == seen["counter"]
            assert p.returncode == seen["resume_rc"] and p.stdout == seen["resume_out"].encode()
            seen.update(resume2_rc=p.returncode, resume2_out=p.stdout.decode(errors="replace"),
                        counter=counter)
        return seen


def refused(name, seen, launches=1):
    assert seen["rc"] == 1 and "unverified report" in seen["err"], seen
    assert seen["mine"] == launches and seen["theirs"] == 0, seen
    assert seen["out"].splitlines()[1:] == ["finished Failed"], seen
    body = seen["journal"]
    assert body.count(b"admit process-") == body.count(b"done process-") == launches, body
    assert seen["resume_rc"] == 1 and seen["resume2_rc"] == 1, seen
    assert seen["resume_mine"] == 0 and len(seen["counter"]) == launches, seen
    assert seen["resume_out"] == seen["resume2_out"] == seen["out"], seen
    assert "unverified report" in seen["resume_err"], seen
    print(f"PASS {name}: exit 1, 'unverified report', {launches} launch, replay without relaunch")


def accepted(name, seen):
    assert seen["rc"] == 0 and seen["mine"] == 1 and seen["theirs"] == 0, seen
    body = seen["journal"]
    assert body.count(b"admit process-") == body.count(b"done process-") == 1, body
    assert seen["out"].splitlines()[1:] == ["finished Done", expected], seen
    assert seen["resume_rc"] == 0 and seen["resume2_rc"] == 0 and seen["resume_mine"] == 0, seen
    assert seen["resume_out"] == seen["out"] == seen["resume2_out"], seen
    assert len(seen["counter"]) == 1, seen
    print(f"PASS {name}: exit 0, exact text, one launch, replay without relaunch")


def main():
    accepted("correct JSON", case("ok"))

    for code in (1, 7, 42, 255):
        refused(f"exit code {code} with exact JSON", case(f"code{code}"))

    for size in (1025, 2048, 8192):
        refused(f"stderr overflow {size} bytes, exact JSON on stdout", case(f"err{size}"))
    seen = case("err1000")
    accepted("stderr 1000 bytes under the limit", seen)
    accepted("boundary: stderr exactly 1024 bytes equals stderr_limit", case("err1024"))
    seen = case("err1024", limit=1023)
    refused("stderr 1024 bytes with stderr_limit=1023", seen)

    # Effect done, response lost: the driver killed its own CLI child while the
    # program was waiting; then the program was released. No strace, no kill from inside.
    seen = case("lost")
    assert seen["rc"] == -9 and seen["out"].splitlines()[1:] == [], seen
    assert seen["journal"].count(b"admit process-") == 1 and b"done process-" not in seen["journal"], seen
    for key in ("resume", "resume2"):
        assert seen[key + "_rc"] == 3 and "unknown process-1" in seen[key + "_out"], seen
        assert "no confirmed result" in seen[key + "_out"], seen
    assert seen["resume_mine"] == 0 and seen["counter"] == ["lost"], seen
    print("PASS lost response after the effect: driver kill, resume twice -> code 3, "
          "'unknown process-1', no relaunch")

    # A grant named by the machine but issued for somebody else.
    for name, kw in (("grant key 'write' instead of 'read'", dict(grant_key="write")),
                     ("grant 'read' pinned to another program", dict(grant_for_other=True))):
        seen = case("ok", **kw)
        assert seen["rc"] == 1 and seen["mine"] == seen["theirs"] == 0 and seen["counter"] == [], seen
        assert "unverified report" in seen["err"], seen
        body = seen["journal"]
        assert body.count(b"admit process-") == 1 and b"done process-1 refused NoResult" in body, body
        assert seen["resume_rc"] == 1 and seen["resume_mine"] == seen["resume_theirs"] == 0, seen
        assert seen["resume_out"] == seen["out"] and seen["counter"] == [], seen
        print(f"PASS foreign grant, {name}: exit 1, 'unverified report', nothing launched, replay")

    # One key written twice, the second copy through a JSON unicode escape.
    body = GOOD.encode()
    key = b'"\\u006futput":'
    plain = b'"output":'
    value = body[body.index(b":") + 1:]  # "ok ..." plus the closing brace
    first = lambda head: b"{" + head + value[:-1]
    second = lambda head: b"," + head + value
    variants = {
        "escaped key after plain key": first(plain) + second(key),
        "plain key after escaped key": first(key) + second(plain),
        "escaped key twice": first(key) + second(key),
        "plain key twice": first(plain) + second(plain),
    }
    for name, payload in variants.items():
        assert json.loads(payload.decode("utf-8")) == {"output": expected}, name  # lenient reader: one key
        seen = case("ok", report=payload)
        refused(f"duplicate key: {name}", seen)
    seen = case("ok", report=b"{" + key + value)
    accepted("single key through a unicode escape", seen)
    print("PASS report_extra.py")


main()
