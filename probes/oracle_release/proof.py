"""Integration proof. Supply an empty evidence directory outside the worktree."""

import base64
import json
from pathlib import Path
import subprocess
import sys

from local_oracle import REPO, REVIEW_PATH, SOURCE, TAG, digest, git, load, save

HERE = Path(__file__).resolve().parent
CLI, BASE_NOVA, NOVA, OUT = (Path(arg).resolve() for arg in sys.argv[1:])
CHAIN = load(NOVA)
FIXTURE = git(NOVA, "rev-parse", "HEAD").decode().strip()
REVIEW = json.loads(git(NOVA, "show", f"{FIXTURE}:{REVIEW_PATH}"))
assert FIXTURE != SOURCE
assert git(BASE_NOVA, "rev-parse", "HEAD").decode().strip() == SOURCE
SUMS_EFFECT = "upload:SHA256SUMS"


def stage(name, *, lose=None, source=FIXTURE, target=None, run_sha=None, missing=False):
    case = OUT / name
    case.mkdir(mode=0o700)
    directory = case / "dist/release"
    directory.mkdir(parents=True)
    archives = CHAIN.archives("0.1.19", directory)
    for path in archives:
        if missing and "windows" in path.name:
            continue
        path.write_bytes(f"SYNTHETIC ORCHESTRATION FIXTURE: {path.name}\n".encode())
        if "-macos-" in path.name:
            path.with_name(path.name + ".sha256").write_text(
                f"{digest(path.read_bytes())}  {path.name}\n")
    save(case / "prepared-hashes.json", {p.name: digest(p.read_bytes()) for p in directory.iterdir()})
    save(case / "double.json", dict(
        about=REVIEW["about"], target=target or source, writes=[], releases=[], lose=lose,
        runs={workflow: [dict(id=index, head_sha=(run_sha or source) if index == 3 else source,
                              event="push", status="completed", conclusion="success")]
              for index, workflow in enumerate(CHAIN.PACKAGING, 1)},
    ))
    return case


def state(case):
    return json.loads((case / "double.json").read_text())


def call(case, *args):
    result = subprocess.run([CLI, *args], cwd=case, capture_output=True, timeout=30)
    log = case / "executor.log"
    with log.open("ab") as file:
        file.write(f"$ alula {' '.join(map(str, args))}\nexit={result.returncode}\n".encode())
        file.write(result.stdout + result.stderr + b"\n")
    assert result.returncode == 0, (log, result.stdout, result.stderr)
    return result.stdout


def exercise(case, name, mode, exit_code, *, draft_id=None, source=FIXTURE, root=NOVA):
    request = dict(repo=REPO, tag=TAG, source_sha=source, root=str(root), mode=mode,
                   draft_id=draft_id,
                   sha256=json.loads((case / "prepared-hashes.json").read_text()))
    program = case / "local_oracle.py"
    if not program.exists():
        program.write_bytes((HERE / program.name).read_bytes())
        program.chmod(0o500)
    inputs = dict(program=str(program), argv=[], folder=str(case), stdin=json.dumps(request))
    grant = json.dumps(dict(inputs, lifetime="foreground")).encode()
    (case / "grant.json").write_bytes(grant)
    input_path = case / f"{name}.input.json"
    input_path.write_text(json.dumps(inputs))
    config = case / f"{name}.toml"
    config.write_text(f'authority = "{case}"\ngrant_sha256 = "{digest(grant)}"\n'
                      'timeout_ms = 15000\nstdout_limit = 16000\nstderr_limit = 4000\n')
    prepare = ("prepare", HERE / "oracle.alula.md", "--id", name, "--registry",
               HERE / "registry.md", "--config", config, "--input", input_path)
    before = state(case)
    assert not call(case, *prepare)
    assert not call(case, *prepare)
    assert state(case) == before
    result = call(case, "resume", name).decode()
    payload, _, _ = result.split("finished Done", 1)[-1].strip().partition("\n")
    assert "finished Done\n" in result, result
    receipt = json.loads(payload)["fields"]
    assert receipt["code"] == exit_code, receipt
    stdout = bytes.fromhex(receipt["stdout_hex"]).decode()
    stderr = bytes.fromhex(receipt["stderr_hex"]).decode()
    with (case / "oracle.log").open("a") as log:
        log.write(f"{name}: {exit_code}\n{stdout}{stderr}\n")
    after = state(case)
    assert call(case, "resume", name).decode() == result
    assert state(case) == after
    if mode == "verify":
        assert after == before
        assert not any(line.startswith(("local POST", "local PATCH", "local DELETE"))
                       for line in stdout.splitlines())
    print(name, "exit", exit_code, "writes", after["writes"], flush=True)
    return stdout + stderr


assert OUT.is_dir() and not list(OUT.iterdir())
baseline = stage("exact-baseline", source=SOURCE)
assert "review README.md again" in exercise(
    baseline, "exact-baseline", "attach", 1, source=SOURCE, root=BASE_NOVA)
assert not state(baseline)["writes"]

for name, kwargs, needle in (
    ("foreign-tag", dict(target="b" * 40), "does not point"),
    ("foreign-run", dict(run_sha="b" * 40), "gave up waiting"),
    ("missing-archive", dict(missing=True), "missing or empty"),
):
    case = stage(name, **kwargs)
    assert needle in exercise(case, name, "attach", 1)
    assert not state(case)["writes"]

case = stage("wrong-sha")
assert "gave up waiting" in exercise(case, "wrong-sha", "attach", 1, source="b" * 40)
assert not state(case)["writes"]

case = stage("failed-packaging")
failed = state(case)
failed["runs"][CHAIN.MACOS_WORKFLOW][0]["conclusion"] = "failure"
save(case / "double.json", failed)
assert "ended with 'failure'" in exercise(case, "failed-packaging", "attach", 1)
assert not state(case)["writes"]

case = stage("normal")
assert "complete and judged" in exercise(case, "normal", "attach", 0)
assert len(state(case)["writes"]) == 7

case = stage("lost-after-create", lose="create")
assert "lost the response" in exercise(case, "lost-create", "attach", 2)
assert "differ from the prepared set" in exercise(case, "partial", "verify", 1, draft_id=101)
assert state(case)["writes"] == ["create"]

case = stage("lost-after-sums", lose=SUMS_EFFECT)
assert "lost the response" in exercise(case, "lost-sums", "attach", 2)
initial = state(case)
assert len(initial["writes"]) == 7 and len(initial["releases"]) == 1
assert initial["writes"][0] == "create" and initial["writes"][-1] == SUMS_EFFECT
assert all(effect.startswith("upload:") for effect in initial["writes"][1:])
assert "verified draft id=101" in exercise(case, "verify-first", "verify", 0)
assert "verified draft id=101" in exercise(case, "verify-again", "verify", 0, draft_id=101)
assert "known ID" in exercise(case, "wrong-id", "verify", 1, draft_id=999)
pristine = state(case)
modified = state(case)
asset = modified["releases"][0]["assets"][0]
data = base64.b64decode(asset["bytes"])
asset["bytes"] = base64.b64encode(bytes([data[0] ^ 1]) + data[1:]).decode()
save(case / "double.json", modified)
assert "draft bytes differ" in exercise(case, "same-size-change", "verify", 1, draft_id=101)

modified = json.loads(json.dumps(pristine))
modified["releases"][0]["assets"][0]["digest"] = "sha256:" + "0" * 64
save(case / "double.json", modified)
assert "draft guard did not pass" in exercise(case, "guard-red", "verify", 1, draft_id=101)
save(case / "double.json", dict(initial, fail_read=True))
assert "injected local asset read failure" in exercise(case, "failed-read", "verify", 1, draft_id=101)

save(case / "double.json", dict(initial, target="b" * 40))
assert "does not point" in exercise(case, "foreign-target-verify", "verify", 1, draft_id=101)

save(case / "double.json", dict(initial, releases=[*initial["releases"], {
    **initial["releases"][0], "id": 999,
}]))
assert "exactly one draft" in exercise(case, "duplicate-drafts", "verify", 1)

save(case / "double.json", dict(initial, change_on_read=True))
assert "changed during reconciliation" in exercise(case, "changed-on-read", "verify", 1, draft_id=101)
assert state(case)["writes"] == initial["writes"]

case = stage("absent")
assert "exactly one draft" in exercise(case, "absent", "verify", 1)
print("PASS")
