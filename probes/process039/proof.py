"""Named exact grants: one pinned manifest selects by the request's grant name."""
import hashlib, json, shutil, subprocess as sp, sys, tempfile
from pathlib import Path

cli = Path(sys.argv[1]).resolve()
here = Path(__file__).resolve().parent
py = Path(sys.executable).resolve().as_posix()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def snapshot_id(repo, program):
    return sp.check_output([cli, "snapshot-id", repo, program], text=True).strip()


def entry(program, argv, folder, snapshot=None, stdin="", **extra):
    snapshot = snapshot_id(folder, program) if snapshot is None else snapshot
    return dict(program=program, program_sha256=sha(Path(program).read_bytes()), argv=list(argv),
                folder=folder.as_posix(), stdin=stdin, lifetime="foreground", snapshot_id=snapshot, **extra)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    repo = root / "repo"
    sp.run(["git", "init", "-q", repo], check=True)
    (repo / "tracked").write_text("one\n")
    (repo / "other").write_text("two\n")
    sp.run(["git", "-C", repo, "add", "-A"], check=True)
    sp.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "c1"], check=True)
    clean = snapshot_id(repo, "/usr/bin/git")

    def configure(grants):
        body = json.dumps({"version": 1, "grants": grants}).encode()
        (root / "grant.json").write_bytes(body)
        (root / "executor.toml").write_text(f'authority = "{root.as_posix()}"\ngrant_sha256 = "{sha(body)}"\n'
                                            'timeout_ms = 5000\nstdout_limit = 4096\nstderr_limit = 1024\n')

    def request(grant, spec, **change):
        base = dict(grant=grant, program=spec["program"], argv=spec["argv"], folder=spec["folder"], stdin=spec["stdin"])
        base.update(change)
        return base

    def start(req):
        (root / "input.json").write_text(json.dumps(req))
        return [cli, "start", here / "process.alula.md", "--registry", here / "registry.md",
                "--config", str(root / "executor.toml"), "--input", str(root / "input.json")]

    def run(args, rc=0):
        p = sp.run(args, cwd=root, capture_output=True, text=True, timeout=90)
        assert p.returncode == rc, (p.returncode, p.stdout, p.stderr)
        return p

    diff = entry("/usr/bin/git", ["diff", "--check", "HEAD"], repo, clean)
    status = entry("/usr/bin/git", ["status", "--short"], repo, clean)
    marker = entry(py, ["-I", "-c", "import os; from pathlib import Path; Path('../marker').open('a').write(os.environ['FIXED']); print(os.environ['FIXED'])"],
                   repo, env={"set": {"FIXED": "fixed=value"}})
    for field, reason in [("program_sha256", "program changed"), ("snapshot_id", "snapshot drift")]:
        configure({"diff-check": diff, "status": dict(status, **{field: "0" * 64})})
        assert reason in run(start(request("diff-check", diff)), 1).stderr
    print("PASS a second grant for the same program cannot borrow either pin")
    configure({"diff-check": diff, "status": status, "marker": marker})
    out = run(start(request("diff-check", diff))).stdout
    assert out.splitlines()[-1] == "", out
    key = out.split()[1]
    assert run([cli, "resume", key]).stdout == out
    print("PASS exact named grant runs git diff --check HEAD and replays on resume")

    for bad in (request("status", diff), request("diff-check", status), request("nope", diff),
                request("diff-check", diff, argv=["diff", "--check"]),
                request("diff-check", diff, folder=(root / "other-folder").as_posix()),
                request("diff-check", diff, stdin="x")):
        p = run(start(bad), 1)
        assert "no_result" in p.stderr, p.stderr
    assert not (repo / "nope").exists() and not (root / "marker").exists()
    legacy = {k: v for k, v in request("diff-check", diff).items() if k != "grant"}
    run(start(legacy), 1)
    print("PASS wrong name, wrong arguments, folder, stdin and the legacy shape refuse without a launch")

    # Arguments reach the child literally: no shell splits the quoted text.
    out = run(start(request("marker", marker))).stdout
    assert out.splitlines()[-1] == b"fixed=value\n".hex() and (root / "marker").read_text() == "fixed=value", out
    assert not (repo / "nope").exists()
    print("PASS literal argv without a shell and the exact environment of the entry")

    (root / "marker").unlink()
    (repo / "tracked").write_bytes(b"one  \n")
    assert "snapshot drift" in run(start(request("diff-check", diff)), 1).stderr
    print("PASS worktree-only drift")

    # A changed manifest: the pinned bytes no longer match, even for an unchanged entry.
    (repo / "tracked").write_text("one\n")
    sp.run(["git", "-C", repo, "add", "tracked"], check=True)
    tampered = json.loads((root / "grant.json").read_bytes())
    tampered["grants"]["diff-check"]["argv"] = ["clean", "-fd"]
    (root / "grant.json").write_text(json.dumps(tampered))
    p = run(start(request("diff-check", diff)), 1)
    assert "process grant changed" in p.stderr, p.stderr
    assert (repo / "other").exists()
    configure({"diff-check": diff, "status": status, "marker": marker})
    print("PASS a changed grant is refused by the pinned digest")

    # A prepared instance refuses drift on resume and launches once it is restored.
    (root / "input.json").write_text(json.dumps(request("marker", marker)))
    prepare = [cli, "prepare", here / "process.alula.md", "--id", "prepared", "--registry", here / "registry.md",
               "--config", str(root / "executor.toml"), "--input", str(root / "input.json")]
    resume = [cli, "resume", "prepared"]
    fresh = entry(py, marker["argv"], repo, snapshot_id(repo, py), env={"set": {"FIXED": "fixed=value"}})
    configure({"marker": fresh})
    assert run(prepare).stdout == ""
    index = (repo / ".git" / "index").read_bytes()
    (repo / "other").write_text("drift\n")
    p = run(resume, 1)
    assert "snapshot drift" in p.stderr and not (root / "marker").exists(), p.stderr
    (repo / ".git" / "index").write_bytes(index)
    (repo / "other").write_text("two\n")
    out = run(resume).stdout
    assert out.splitlines()[-1] == b"fixed=value\n".hex() and (root / "marker").read_text() == "fixed=value", out
    assert run(resume).stdout == out and (root / "marker").read_text() == "fixed=value"
    print("PASS prepared instance: drift refuses on resume, restore launches exactly once")

    # Program bytes are bound too: a copied executable that changes is refused at start.
    copy = root / "python-copy"
    shutil.copyfile(py, copy)
    copy.chmod(0o755)
    copied = entry(copy.as_posix(), marker["argv"], repo, snapshot_id(repo, copy.as_posix()), env={"set": {"FIXED": "copy"}})
    configure({"copy": copied})
    out = run(start(request("copy", copied))).stdout
    assert out.splitlines()[-1] == b"copy\n".hex()
    with copy.open("ab") as f:
        f.write(b"#")
    p = run(start(request("copy", copied)), 1)
    assert "program changed" in p.stderr, p.stderr
    print("PASS program_sha256 refuses a changed executable before launch")

    for broken in ({"version": 2, "grants": {}}, {"version": 1, "grants": []},
                   {"version": 1, "grants": {"bad name": diff}},
                   {"version": 1, "grants": {"d": dict(diff, lifetime="managed")}},
                   {"version": 1, "grants": {"d": dict(diff, snapshot_id="zz")}},
                   {"version": 1, "grants": {"d": {k: v for k, v in diff.items() if k != "program_sha256"}}}):
        (root / "grant.json").write_text(json.dumps(broken))
        (root / "executor.toml").write_text(f'authority = "{root.as_posix()}"\ngrant_sha256 = "{sha((root / "grant.json").read_bytes())}"\n'
                                            'timeout_ms = 5000\nstdout_limit = 4096\nstderr_limit = 1024\n')
        run(start(request("d", diff)), 1)
    print("PASS malformed manifests are refused")
