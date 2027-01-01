"""Private acceptance fixture. Git is real, review and merge records are synthetic."""
import hashlib
import json
import subprocess


def prepare(root, data):
    repo = root / "release"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c",
                                        "user.email=t@example.org", "-c", "commit.gpgsign=false",
                                        "-C", str(repo), *args])

    git("init", "-q", "-b", "release")
    git("commit", "-qm", "base", "--allow-empty")
    base = git("rev-parse", "HEAD").decode().strip()
    (repo / "a").write_bytes(b"reviewed\n")
    git("add", "a")
    git("commit", "-qm", "candidate")
    candidate = git("rev-parse", "HEAD").decode().strip()
    patch = git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--binary",
                "--full-index", base, candidate, "--")
    instance = root / "instance"
    instance.mkdir()
    record = dict(version=1, instance=str(instance), artifact="a"*64, snapshot="b"*64,
                  candidate=candidate, head=candidate, evidence="c"*64, base=base,
                  clean=True, outcome="merged")
    report = root / "proof"
    record["evidence"] = hashlib.sha256(data["sha256"].encode()).hexdigest()
    raw = json.dumps(record).encode()
    (instance / ("merge-" + record["snapshot"] + ".json")).write_bytes(raw)
    work = {k: record[k] for k in ("instance", "artifact", "snapshot", "evidence", "base")}
    work.update(repo=str(repo), branch="release", reviewer="thr_review", reviewSnapshot="d"*64,
                patch=hashlib.sha256(patch).hexdigest(), receipt=hashlib.sha256(raw).hexdigest())
    data.update(work=work, head=candidate)
    work["reports"] = [str(report)]
    text = f'ALULA_ACCEPT {candidate} {work["evidence"]} {work["reviewSnapshot"]}'
    event = dict(seq=8, threadId="thr_p", type="client/turn/requested",
                 data=dict(source="tell", senderThreadId="thr_review", input=[dict(type="text", text=text)]))
    decision = json.dumps(event).encode()
    (root / "t.accept").write_bytes(decision)
    pin = hashlib.sha256(decision).hexdigest()
    state = dict(final_kind="answer", pins=dict(artifact_id=work["artifact"]), seen_events=[
        dict(producer="review:thr_p:thr_review", event_id="8", fingerprint=pin),
        dict(producer="merge", event_id=pin, fingerprint=work["receipt"])])
    (instance / "inst.snapshot").write_text(json.dumps(dict(data=json.dumps(state))))
    return git
