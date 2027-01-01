"""Exercise ReviewTurn against the native issuance probe's unmodified challenge."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

if not __debug__:
    raise SystemExit("assertions required")
cli, fixture, program = (Path(arg).resolve(strict=True) for arg in sys.argv[1:])
here = Path(__file__).resolve().parent


sys.path.insert(0, str(here))
from owner_fixture import install


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(name):
    return (fixture / name).read_bytes().decode()


def project():
    patch, evidence, snapshot = read("challenge").split(" ")
    pins = dict(program=str(program), server="server", project="proj", host="linux",
                parent="thr_p", request="req", turn="t-1", instance="demo", generation=1,
                wave=2, slot=3, attempt=4, repo=sha(fixture / "repo"), key=sha(fixture / "task"),
                base=read("base"), tree=read("tree"), rights=sha(fixture / "rights"),
                checks=sha(fixture / "checks"), patch=sha(fixture / "change.patch"),
                evidence=evidence, snapshot=sha(fixture / "snapshot"))
    assert pins["patch"] == patch and pins["snapshot"] == snapshot
    for role in ("author", "reviewer"):
        directory = role + ".agent/"
        pins[role] = read(role + ".id").removesuffix("\n")
        pins[role + "_issue"] = sha(fixture / directory / "agent.json")
        pins["prompt" if role == "reviewer" else "author_prompt"] = read(directory + "prompt")
        prefix, digest = read(directory + "manifest").rsplit("\n", 1)
        assert digest == sha(fixture / directory / "prompt")
        fields = {k: read(directory + k) for k in ("issued", "receipt", "completed")}
        pins[role + "_record"] = {"$record": "Issue", "fields": dict(fields, prefix=prefix)}
    return pins


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    repo = root / "repo"
    subprocess.run(["git", "init", "-q", repo], check=True)
    subprocess.run(["git", "-C", repo, "-c", "user.name=probe", "-c", "user.email=p@example.org",
                    "commit", "-qm", "base", "--allow-empty"], check=True)
    snapshot = subprocess.check_output([cli, "snapshot-id", repo, program]).decode().strip()
    grants = {}
    for op in ("status", "show", "output", "log"):
        args = ["status"] if op == "status" else ["thread", op, "thr_r"]
        if op == "log":
            args.append("--all")
        grants[op] = dict(program=str(program), folder=str(repo), argv=args + ["--json"], stdin="",
                          program_sha256=sha(program), snapshot_id=snapshot, lifetime="foreground",
                          env={"set": {"PATH": "/usr/bin:/bin"}})
    grant = root / "grant.json"
    grant.write_text(json.dumps(dict(version=1, grants=grants)))
    (root / "executor.toml").write_text(
        f'authority = "{tmp}"\ngrant_sha256 = "{sha(grant)}"\n'
        'timeout_ms = 5000\nstdout_limit = 65536\nstderr_limit = 1024\n')
    native = subprocess.check_output([here / "attempt", sha(program), fixture, program, "owner", repo],
                                     env=dict(BB_CLI=str(program), PATH="/usr/bin:/bin"), timeout=30)
    owner = install(root, dict(project(), folder=str(repo)), native)
    identity = subprocess.check_output([here / "attempt", sha(program), fixture, program,
                                        "observe", repo, native.decode(), owner.parent], timeout=30).decode()
    assert identity
    for mode in ("accept", "reject", "drift"):
        (fixture / "mode").write_text(mode)
        inputs = dict(project(), folder=str(repo))
        if mode == "drift":
            inputs["attempt"] += 1
        (root / "input.json").write_text(json.dumps(inputs))
        result = subprocess.run([cli, "start", here / "review-turn.alula.md", "--registry",
                                 here / "review-registry.md", "--config", "executor.toml",
                                 "--input", "input.json"], cwd=root, capture_output=True, timeout=60)
        assert result.returncode == int(mode == "drift"), result
        lines = result.stdout.decode().splitlines()
        instance = lines[0].split()[1]
        journal = root / ".alula" / instance / "inst.journal"
        if mode == "drift":
            assert lines[1:] == ["finished Unknown"] and not journal.exists()
        else:
            assert lines[1:] == ["finished Done", "ALULA_" + mode.upper() + " " + read("challenge")]
            before = journal.read_bytes()
            assert before.count(b"admit process-") == before.count(b"done process-") == 8
            assert before.count(b"admit files-") == before.count(b"done files-") == 2
            assert subprocess.check_output([cli, "resume", instance], cwd=root) == result.stdout
            captured = root / "captured"
            captured.write_bytes(result.stdout)
            command = [here / "attempt", sha(program), fixture, program, "current", repo,
                       native.decode(), owner.parent, instance, captured, sha(captured), identity]

            def current(expected, args=command):
                r = subprocess.run(args, capture_output=True, timeout=30,
                                   env=dict(BB_CLI=str(program), PATH="/usr/bin:/bin"))
                assert r.returncode == expected and not r.stdout, (mode, r)

            expected = 0 if mode == "accept" else 2
            current(expected)
            current(3, command[:6] + ["0" * 64] + command[7:])
            current(3, command[:8] + ["other"] + command[9:])
            if mode == "accept":
                paths = ["repo", "task", "base", "tree", "rights", "checks", "snapshot",
                         "change.patch", "challenge"]
                for role in ("author", "reviewer"):
                    paths.append(role + ".id")
                    paths.extend(role + ".agent/" + k for k in
                                 ("manifest", "prompt", "issued", "receipt", "completed", "agent.json"))
                for target in [fixture / k for k in paths] + [owner, captured]:
                    original = target.read_bytes()
                    saved = target.with_name(target.name + ".saved")
                    assert not saved.exists()
                    target.rename(saved)
                    try:
                        if target == owner:
                            target.write_bytes(original)
                            current(3)
                        if target == captured:
                            target.write_bytes(original.replace(b"ALULA_ACCEPT", b"ALULA_REJECT"))
                        elif target.name == "receipt":
                            target.write_bytes(original + b" ")
                        else:
                            target.write_bytes(original + b"x")
                        if target.name == "rights":
                            assert subprocess.check_output([cli, "resume", instance], cwd=root) == result.stdout
                        current(3)
                        target.unlink()
                        current(3)
                    finally:
                        saved.replace(target)
                print("PASS stale replay and 25 changed + 25 missing owner inputs")
            current(expected)
            assert journal.read_bytes() == before
    print("PASS native challenge through ReviewTurn, accept/reject, replay and attempt drift")
