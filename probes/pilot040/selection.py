"""Run inside the Nova slot. Only prepare inputs and check observable effects."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

HERE = Path(__file__).resolve().parent


def digest(data):
    return sha256(data).hexdigest()


FAULTS = ("spoof", "duplicate", "cut", "foreign", "overflow", "closed", "wrong-code", "wrong-root")


def faulty_program(root, mode):
    path = root / "fault"
    path.write_text("""#!/usr/bin/python3 -I
import json, os, sys
mode = %r
args = sys.argv
fd = int(args[args.index("--selection-events-fd") + 1])
rid = args[args.index("--run-id") + 1]
name = args[args.index("--filter") + 1]
event = dict(event="selection_empty", schema=1, run_id=rid, filter=name,
             roots=[args[2]], discovered_files=1, selected=0, started=0)
if mode == "foreign":
    event["run_id"] += "x"
if mode == "wrong-root":
    event["roots"][0] += "/other"
record = (json.dumps(event) + "\\n").encode()
if mode == "spoof":
    os.write(1, record)
    os.write(2, record)
elif mode != "closed":
    os.write(fd, {"duplicate": record * 2, "cut": record[:-1],
                  "overflow": record.rjust(4097)}.get(mode, record))
os.close(fd)
raise SystemExit(2 if mode == "wrong-code" else 1)
""" % mode)
    path.chmod(0o700)
    return path


def case(cli, nova, root, mode, end, steps, pilot=None):
    root.mkdir(mode=0o700)
    repo = root / "repo"
    directory = "novac/src/pipeline" if pilot else "src"
    module = repo / directory
    module.mkdir(parents=True)
    name = "D314Any" if pilot else "Needle56"
    stem = "with_test" if pilot else "actual_test"
    rid = uuid.uuid4().hex
    original = stem if mode in ("original", "failed") else name
    body = 'test "Needle56: example" { assert(true) }'
    if mode == "zero":
        body = body.replace(name, "Other")
    if mode == "two":
        body += '\n' + body.replace("example", "second")
    if mode in ("failed", "retry-fails"):
        body = body.replace("true", "false")
    source = module / (stem + ".nv")
    if pilot:
        archive = pilot / "base.tar"
        patch = pilot / "input/change.patch"
        assert digest(archive.read_bytes()) == "c34da0a5e39db2e12bfd5e16c07e404e0d5c6a2bd4eb2d6fe4b52826f7805aee"
        assert digest(patch.read_bytes()) == "23b4b17cdecf7c4a050a16442831cc6dc6d4aece44f13be2f6cfcdc7c6dab32d"
        subprocess.run(["tar", "-xf", archive, "-C", repo, "nova.toml", "novac/",
                        "compiler-codegen/nova_rt/effects.h"], check=True)
    else:
        (repo / "nova.toml").write_text('[package]\nname = "sample"\nversion = "0.1.0"\n[lib]\nsrc = "src"\n')
        source.write_text("module sample\n")

    def run(*cmd, rc=0):
        p = subprocess.run(cmd, cwd=root, capture_output=True, timeout=2400 if pilot else 360)
        assert p.returncode == rc, (mode, p.returncode, p.stdout[:300], p.stderr[-500:])
        return p.stdout

    run("git", "init", "-q", repo)
    run("git", "-C", repo, "add", ".")
    run("git", "-C", repo, "-c", "user.name=test", "-c", "user.email=t@example.org", "commit", "-qm", "base")
    if pilot:
        run("git", "-C", repo, "apply", patch)
        assert run("git", "hash-object", source).strip() == b"8a8071408e3bf64c592d00d6a1e7472a254c9375"
    else:
        source.write_text("module sample\n" + body + "\n")
    changed = run("git", "-C", repo, "diff", "--name-only", "--", directory).decode().splitlines()
    assert changed == [source.relative_to(repo).as_posix()]
    run("git", "-C", repo, "add", ".")
    run("git", "-C", repo, "-c", "user.name=test", "-c", "user.email=t@example.org", "commit", "-qm", "change")
    if pilot:
        # Nova initializes the workspace cache even on an empty selection.
        # Pin the kit's already-built archive before sealing the checkout.
        library = (pilot / "libuv.a").read_bytes()
        assert digest(library) == "d8db978dc6d5d020c97e571d1fe4ad6d08642b6f0733070f9a5353396aa70da3"
        cache = repo / "target/libuv-cache/85a8415ddd0a2d3b"
        cache.mkdir(parents=True)
        (cache / "libuv.a").write_bytes(library)
        (cache / ".nova-build.lock").touch()
    if mode in FAULTS:
        nova = faulty_program(root, mode)
    pin = run(cli, "snapshot-id", repo, nova).decode().strip()
    env = {k: os.environ[k] for k in ("NOVA_STD_PATH", "NOVA_RT_DIR", "NOVA_CG_INCLUDE",
           "NOVA_GC_LIB_DIR", "NOVA_GC_INCLUDE_DIR", "LD_LIBRARY_PATH") if k in os.environ}
    env.update(HOME=str(root), PATH="/usr/bin:/bin", NOVA_DAEMON="0", NOVA_HOME=str(root / "home"))
    common = dict(program=str(nova), folder=str(repo), lifetime="foreground", stdin="",
                  snapshot_id=pin, program_sha256=digest(nova.read_bytes()), env={"set": env})
    policy = dict(directory=directory, module="novac.pipeline" if pilot else "sample", filter=original, run_id=rid,
                  changed=[Path(f).name for f in changed])
    fallback = "other_test" if mode == "wrong-grant" else ("unused_test" if original == stem else stem)
    if mode == "wrong-run":
        policy["run_id"] += "x"
    if mode == "incomplete":
        policy.pop("changed")
    def args(value):
        return ["test", str(module), "--filter", value, "--jobs", "1", "--timeout", "1200"]
    grants = dict(selection_primary=dict(common, argv=args(original) + ["--run-id", rid], selection=policy),
                  selection_replacement=dict(common, argv=args(fallback)))
    data = json.dumps(dict(version=1, grants=grants)).encode()
    (root / "grant.json").write_bytes(data)
    timeout = 1800000 if pilot else 240000
    limit = 1 if mode == "truncated" else 65536
    (root / "executor.toml").write_text(f'authority = "{root}"\ngrant_sha256 = "{digest(data)}"\n'
                                        f'timeout_ms = {timeout}\nstdout_limit = 65536\nstderr_limit = {limit}\n')
    inputs = dict(nova=str(nova), folder=str(repo), root=str(module), filter_name=original,
                  run_id=rid, replacement=fallback)
    (root / "input.json").write_text(json.dumps(inputs))
    command = ["start", HERE / "selection.alula.md", "--registry", HERE / "process-registry.md",
               "--config", "executor.toml", "--input", "input.json"]
    for i in range(3):
        trace = root / f"trace-{i}"
        output = run("strace", "-f", "-qq", "-s", "2048", "-e", "trace=execve,execveat",
                     "-o", trace, cli, *command, rc=int(end == "Failed"))
        launches = [line for line in trace.read_text().splitlines()
                    if f'execve("{nova}", ["{nova}", "test",' in line]
        if i:
            assert not launches and output == first and journal.read_bytes() == before
            continue
        assert output.splitlines()[1] == f"finished {end}".encode(), (mode, output)
        assert len(launches) == steps, (mode, launches)
        assert "--selection-events-fd" in launches[0] and rid in launches[0]
        if steps == 2:
            assert json.dumps([str(nova)] + args(stem)) in launches[1]
        first = output
        journal = root / ".alula" / first.split()[1].decode() / "inst.journal"
        before = journal.read_bytes()
        assert before.count(b"admit process-") == before.count(b"done process-") == steps
        command = ["resume", first.split()[1].decode()]
    print("PASS", mode, end, steps, digest(before), flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (4, 5):
        sys.exit("selection.py CLI NOVA NEW_OUTPUT [PILOT_D314]")
    cli, nova, base = [Path(p).resolve() for p in sys.argv[1:4]]
    base.mkdir(mode=0o700)
    if len(sys.argv) == 5:
        case(cli, nova, base / "pilot", "pilot", "Replaced", 2, Path(sys.argv[4]).resolve(strict=True))
        sys.exit(0)
    for fault in FAULTS:
        case(cli, nova, base / fault, fault, "Failed", 1)
    for mode, end, steps in [("unique", "Replaced", 2), ("zero", "Failed", 1), ("two", "Failed", 1),
                             ("wrong-grant", "Failed", 1), ("wrong-run", "Failed", 1),
                             ("incomplete", "Failed", 1), ("truncated", "Failed", 1),
                             ("original", "Done", 1), ("failed", "Failed", 1), ("retry-fails", "Failed", 2)]:
        case(cli, nova, base / mode, mode, end, steps)
