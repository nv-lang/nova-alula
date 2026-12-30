"""Agent recovery proof for alula 0.39: local doubles only, no provider and no credentials.

    python3 -I probes/agent039/proof.py /absolute/path/to/alula

Every section runs the CLI in separate processes against the loopback double
of broker.py. Set AGENT039_VERBOSE=1 to print the wire bodies of the
multi-request grant, whose fingerprint the final CLI pins.
"""
import hashlib
import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import tempfile
import time

cli = Path(sys.argv[1]).resolve(strict=True)
fixture = Path(__file__).resolve().parent
Broker = runpy.run_path(str(fixture / "broker.py"))["Broker"]
UNKNOWN, FINISHED, REFUSED = 3, 0, 1


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def key_of(instance, request):
    return sha(f"{instance}:{request}")


def canon(instruction, text):
    """The canonical request text: raw UTF-8, JSON escapes only where JSON needs them."""
    return json.dumps(dict(instruction=instruction, input=text), separators=(",", ":"), ensure_ascii=False)


LEGACY = '{"instruction": "echo",\n "input": "sample"}'
DIGEST = sha(canon("echo", "sample"))
MANIFEST = ('{"version": 1, "requests": [{"instruction": "spawn", "input": "a"},'
            ' {"instruction": "tell", "input": "b"}]}')


class Failure(Exception):
    pass


def check(condition, detail=""):
    if not condition:
        raise Failure(detail if detail else "check failed")


class Stand:
    """One broker and one root of workspaces; the broker port is fixed once."""

    def __init__(self, root):
        self.root = Path(root)
        self.broker = Broker(self.root / "receipts.json")
        self.broker.start()
        self.count = 0

    def authority(self, text):
        folder = self.root / f"auth-{self.count}"
        self.count += 1
        folder.mkdir()
        (folder / "agent.json").write_text(text, encoding="utf-8")
        return folder

    def config(self, authority, name=None):
        path = self.root / f"{name or 'cfg-' + authority.name}.toml"
        raw = (authority / "agent.json").read_bytes()
        path.write_text(f'agent_port = {self.broker.port}\n'
                        f'agent_authority = "{authority}"\n'
                        f'agent_grant_sha256 = "{hashlib.sha256(raw).hexdigest()}"\n')
        return path

    def workspace(self, name):
        ws = self.root / name
        ws.mkdir()
        (ws / "input").write_text("{}", encoding="utf-8")
        return ws

    def start_argv(self, ws, machine, cfg):
        return ["start", str(fixture / machine), "--registry", str(fixture / "registry.md"),
                "--config", str(cfg), "--input", "input"]

    def run(self, argv, ws, timeout=20):
        p = subprocess.run([str(cli), *argv], cwd=ws, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def spawn(self, ws, machine, cfg):
        code, out, err = self.run(self.start_argv(ws, machine, cfg), ws)
        instance = out.splitlines()[0].split()[1] if out.startswith("instance ") else None
        return code, out, err, instance

    def resume(self, ws, instance):
        return self.run(["resume", instance], ws)

    def journal(self, ws, instance):
        return (ws / ".alula" / instance / "inst.journal").read_text()

    def pending(self, code, out, request="agent-1"):
        lines = out.splitlines()
        check(code == UNKNOWN and len(lines) == 2 and lines[1].startswith(f"unknown {request} "), (code, out))

    def finished(self, code, out, answer):
        check(code == FINISHED and out.endswith(f"finished Done\n{answer}\n"), (code, out))

    def close(self):
        self.broker.stop()


def section(name, body):
    with tempfile.TemporaryDirectory(prefix="agent039.") as tmp:
        s = Stand(tmp)
        try:
            result = body(s)
            print(f"PASS {name}" if result is None else f"SKIP {name}: {result}")
        except Failure as e:
            print(f"FAIL {name}: {e}")
            sys.exit(1)
        finally:
            s.close()


def lost_reply_restart(s):
    b = s.broker
    cfg = s.config(s.authority(LEGACY))
    ws = s.workspace("w")
    b.post_mode, b.get_mode = "drop", "miss"
    code, out, _, inst = s.spawn(ws, "agent.alula.md", cfg)
    s.pending(code, out)
    check(out.endswith("agent-transport - resume to reconcile\n"), out)
    key = key_of(inst, "agent-1")
    check(b.posts == [dict(key=key, digest=DIGEST, request=dict(instruction="echo", input="sample"))], b.posts)
    check(b.effects == 1, b.effects)
    lost = f"intend agent-1\nadmit agent-1\ndone agent-1 lost agent-transport\n"
    check(s.journal(ws, inst) == lost, s.journal(ws, inst))
    code, out, _ = s.resume(ws, inst)
    s.pending(code, out)
    check(b.gets == [key] and s.journal(ws, inst) == lost and len(b.posts) == 1, (b.gets, "empty lookup"))
    b.get_mode = "drop"
    for _ in range(2):
        code, out, _ = s.resume(ws, inst)
        s.pending(code, out)
    check(len(b.posts) == 1 and s.journal(ws, inst) == lost, "lost lookup repeated the send")
    b.restart()
    b.get_mode = "ok"
    code, out, _ = s.resume(ws, inst)
    s.finished(code, out, "verified")
    check(b.gets == [key] * 4 and len(b.posts) == 1 and b.effects == 1, (b.gets, len(b.posts), b.effects))
    resolved = s.journal(ws, inst).splitlines()[3]
    check(resolved.startswith("resolved agent-1 applied ") and resolved.endswith(f" agent={key}"), resolved)
    first = s.resume(ws, inst)
    check(first == (FINISHED, out, "") and len(b.gets) == 4, "replay asked the broker")
    b.post_mode = "ok"
    code, out, _, other = s.spawn(ws, "agent.alula.md", cfg)
    s.finished(code, out, "verified")
    check(other != inst and key_of(other, "agent-1") == b.posts[1]["key"] and b.posts[1]["digest"] == DIGEST,
          "fingerprint is not stable for the same request")


WRONG_LOOKUPS = ["wrong_key", "wrong_digest", "no_key", "no_digest", "extra", "answer_int", "answer_null",
                 "bad_json", "empty", "non_utf8", "http500", "redirect", "denied_other", "denied_bare"]


def wrong_receipts(s):
    b = s.broker
    cfg = s.config(s.authority(LEGACY))
    ws = s.workspace("w")
    b.post_mode, b.get_mode = "drop", "miss"
    code, out, _, inst = s.spawn(ws, "agent.alula.md", cfg)
    s.pending(code, out)
    key = key_of(inst, "agent-1")
    lost = s.journal(ws, inst)
    for mode in WRONG_LOOKUPS:
        b.get_mode = mode
        code, out, _ = s.resume(ws, inst)
        s.pending(code, out)
        check(s.journal(ws, inst) == lost and len(b.posts) == 1, mode)
    b.get_mode = "ok"
    code, out, _ = s.resume(ws, inst)
    s.finished(code, out, "verified")
    check(b.gets == [key] * (len(WRONG_LOOKUPS) + 1) and b.effects == 1, len(b.gets))


WRONG_POSTS = ["wrong_key", "garbage", "http500", "empty", "extra", "denied_other"]


def wrong_post_receipts(s):
    b = s.broker
    cfg = s.config(s.authority(LEGACY))
    ws = s.workspace("w")
    b.get_mode = "ok"
    for mode in WRONG_POSTS:
        b.post_mode = mode
        before = len(b.posts)
        code, out, _, inst = s.spawn(ws, "agent.alula.md", cfg)
        s.pending(code, out)
        check(len(b.posts) == before + 1 and b.posts[-1]["digest"] == DIGEST, mode)
        code, out, _ = s.resume(ws, inst)
        s.finished(code, out, "verified")
        check(len(b.posts) == before + 1 and b.gets[-1] == key_of(inst, "agent-1"), (mode, "resubmitted"))


def denial(s):
    b = s.broker
    cfg = s.config(s.authority(LEGACY))
    ws = s.workspace("w")
    b.post_mode, b.get_mode = "denied", "miss"
    code, out, _, inst = s.spawn(ws, "agent.alula.md", cfg)
    s.pending(code, out)
    key = key_of(inst, "agent-1")
    check(b.effects == 0, "a denied request reached the provider")
    b.get_mode = "ok"
    code, out, err = s.resume(ws, inst)
    check(code == REFUSED and out.endswith("finished Failed\n") and err == "alula: no_result\n", (code, out, err))
    resolved = s.journal(ws, inst).splitlines()[-1]
    check(resolved == f"resolved agent-1 refused NoResult agent={key}", resolved)  # the journal keeps the machine word
    again = s.resume(ws, inst)
    check(again == (code, out, err) and len(b.gets) == 1 and len(b.posts) == 1 and b.effects == 0, again)
    # A denial that arrives needs no lookup and leaves the same record.
    b.post_mode = "denied_reply"
    code, out, err, direct = s.spawn(ws, "agent.alula.md", cfg)
    check(code == REFUSED and out.endswith("finished Failed\n") and err == "alula: no_result\n", (code, out, err))
    check(len(b.posts) == 2 and len(b.gets) == 1 and b.effects == 0, (len(b.posts), b.gets))
    check(s.journal(ws, direct).splitlines()[-1] == f"done agent-1 refused NoResult", s.journal(ws, direct))


def crash_during_post(s):
    b = s.broker
    cfg = s.config(s.authority(LEGACY))
    ws = s.workspace("w")
    b.post_mode = "hang"
    p = subprocess.Popen([str(cli), *s.start_argv(ws, "agent.alula.md", cfg)], cwd=ws,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        limit = time.monotonic() + 10
        while not b.posts and time.monotonic() < limit:
            time.sleep(0.05)
        check(len(b.posts) == 1, "no POST arrived")
        os.kill(p.pid, signal.SIGKILL)
        p.wait(timeout=10)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=10)
    instance = b.posts[0]["key"]
    dirs = [d for d in (ws / ".alula").iterdir() if s.journal(ws, d.name).startswith("intend agent-1\n")]
    check(len(dirs) == 1, dirs)
    inst = dirs[0].name
    key = key_of(inst, "agent-1")
    check(s.journal(ws, inst) == "intend agent-1\nadmit agent-1\n", s.journal(ws, inst))
    check(b.effects == 1 and instance == key, "key is not derived from the instance")
    b.post_mode, b.get_mode = "ok", "ok"
    code, out, _ = s.resume(ws, inst)
    s.finished(code, out, "verified")
    check(b.gets == [key] and len(b.posts) == 1 and b.effects == 1, (b.gets, len(b.posts)))


def broker_down(s):
    b = s.broker
    cfg = s.config(s.authority(LEGACY))
    ws = s.workspace("w")
    b.stop()
    code, out, _, inst = s.spawn(ws, "agent.alula.md", cfg)
    s.pending(code, out)
    check(out.endswith("agent-transport - resume to reconcile\n"), out)
    key = key_of(inst, "agent-1")
    lost = s.journal(ws, inst)
    check(lost.endswith("done agent-1 lost agent-transport\n"), lost)
    b.start()
    b.post_mode, b.get_mode = "ok", "miss"
    for _ in range(2):
        code, out, _ = s.resume(ws, inst)
        s.pending(code, out)
    check(b.posts == [] and b.gets == [key] * 2 and s.journal(ws, inst) == lost, "an empty lookup resubmitted")
    code, out, _, inst2 = s.spawn(ws, "agent.alula.md", cfg)
    s.finished(code, out, "verified")
    check(len(b.posts) == 1 and b.posts[0]["key"] == key_of(inst2, "agent-1") != key, "new instance reused the key")
    code, out, _ = s.resume(ws, inst)
    s.pending(code, out)
    check(len(b.posts) == 1, "the stopped instance was resubmitted")


def independent(s):
    b = s.broker
    cfg = s.config(s.authority(LEGACY))
    ws = s.workspace("w")
    b.post_mode, b.get_mode = "drop", "miss"
    _, outa, _, a = s.spawn(ws, "agent.alula.md", cfg)
    _, outb, _, binst = s.spawn(ws, "agent.alula.md", cfg)
    ka, kb = key_of(a, "agent-1"), key_of(binst, "agent-1")
    check([p["key"] for p in b.posts] == [ka, kb] and {p["digest"] for p in b.posts} == {DIGEST}, b.posts)
    ja = s.journal(ws, a)
    b.get_mode = "cross"
    code, out, _ = s.resume(ws, binst)
    s.pending(code, out)
    check(s.journal(ws, binst).endswith("lost agent-transport\n"), "another instance's receipt resolved this one")
    b.get_mode = "ok"
    code, out, _ = s.resume(ws, binst)
    s.finished(code, out, "verified")
    check(s.journal(ws, a) == ja, "resolving one instance touched another")
    code, out, _ = s.resume(ws, a)
    s.finished(code, out, "verified")
    check(b.gets == [kb, kb, ka] and b.effects == 2, b.gets)
    _, _, _, c = s.spawn(ws, "agent.alula.md", cfg)
    kc = key_of(c, "agent-1")
    b.get_mode = "hang"
    holder = subprocess.Popen([str(cli), "resume", c], cwd=ws, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        limit = time.monotonic() + 10
        while kc not in b.gets and time.monotonic() < limit:
            time.sleep(0.05)
        code, out, err = s.resume(ws, c)
        check(code == REFUSED and out == "" and "already owned" in err, (code, out, err))
    finally:
        outs = holder.communicate(timeout=20)
        if holder.poll() is None:
            holder.kill()
            holder.wait(timeout=10)
    check(holder.returncode == UNKNOWN, outs)
    check(b.gets == [kb, kb, ka, kc] and len(b.posts) == 3, (b.gets, len(b.posts), outs))
    check(outs[0].decode().splitlines()[1] == f"unknown agent-1 - no confirmed result for {c}-agent-1", outs)


def chain(s):
    b = s.broker
    cfg = s.config(s.authority(LEGACY))
    ws = s.workspace("w")
    b.post_mode, b.get_mode = "drop_first", "miss"
    code, out, _, inst = s.spawn(ws, "chain.alula.md", cfg)
    s.pending(code, out)
    k1, k2 = key_of(inst, "agent-1"), key_of(inst, "agent-2")
    check([p["key"] for p in b.posts] == [k1], "the second request left a stopped run")
    code, out, _ = s.resume(ws, inst)
    s.pending(code, out)
    check(len(b.posts) == 1, b.posts)
    b.get_mode = "ok"
    code, out, _ = s.resume(ws, inst)
    s.finished(code, out, "verified|verified")
    check([p["key"] for p in b.posts] == [k1, k2] and b.gets == [k1, k1] and len(b.posts) == 2, (b.posts, b.gets))
    first = s.resume(ws, inst)
    check(first == (FINISHED, out, "") and len(b.gets) == 2, "replay asked the broker")
    b.post_mode = "denied"
    code, out, _, inst = s.spawn(ws, "chain.alula.md", cfg)
    s.pending(code, out)
    b.post_mode = "ok"
    code, out, err = s.resume(ws, inst)
    check(code == REFUSED and out.endswith("finished Failed\n"), (code, out))
    check(len(b.posts) == 3 and len(b.gets) == 3 and b.effects == 2, "a refused first request let the second one out")


def grant_changes(s):
    b = s.broker
    auth = s.authority(LEGACY)
    cfg = s.config(auth)
    ws = s.workspace("w")
    b.post_mode, b.get_mode = "drop", "ok"
    code, out, _, inst = s.spawn(ws, "agent.alula.md", cfg)
    s.pending(code, out)
    lost = s.journal(ws, inst)
    file = auth / "agent.json"
    for text in [LEGACY + "\n", '{"instruction": "other", "input": "sample"}', '{"instruction": "echo"}']:
        file.write_text(text, encoding="utf-8")
        code, out, _ = s.resume(ws, inst)
        s.pending(code, out)
        # The reason of the lookup (agent-authorization, agent-receipt, transport) is not
        # reported: every failed reconciliation reads "no confirmed result".
        check(b.gets == [] and s.journal(ws, inst) == lost and len(b.posts) == 1, (text, "asked the broker"))
    file.write_text(LEGACY, encoding="utf-8")
    code, out, _ = s.resume(ws, inst)
    s.finished(code, out, "verified")
    check(b.gets == [key_of(inst, "agent-1")], b.gets)


def answer_fidelity(s):
    b = s.broker
    cfg = s.config(s.authority(LEGACY))
    ws = s.workspace("w")
    answer = 'quote " backslash \\ newline \n unicode юникод 🜏 tab \t end'
    b.post_mode, b.answer = "ok", answer
    code, out, err, inst = s.spawn(ws, "agent.alula.md", cfg)
    s.finished(code, out, answer)
    check(s.resume(ws, inst)[1] == out, "replay changed the answer")
    b.answer = "verified"
    cyrillic = s.config(s.authority('{"instruction":"приказ","input":"фыва"}'), "cfg-cy")
    code, out, _, one = s.spawn(s.workspace("cy1"), "unicode.alula.md", cyrillic)
    s.finished(code, out, "verified")
    code, out, _, two = s.spawn(s.workspace("cy2"), "unicode.alula.md", cyrillic)
    s.finished(code, out, "verified")
    # A request the grant does not name is refused before the broker is asked.
    code, out, err, other = s.spawn(s.workspace("cy3"), "agent.alula.md", cyrillic)
    check(code == REFUSED and out.endswith("finished Failed\n") and err == "alula: no_result\n", (code, out, err))
    check(len(b.posts) == 3, "a request outside the grant reached the broker")
    denied = s.journal(s.root / "cy3", other)
    check(denied == "intend agent-1\nadmit agent-1\ndone agent-1 refused NoResult\n", denied)
    first, second = b.posts[-2:]
    check(first["request"] == second["request"] == dict(instruction="приказ", input="фыва"), first)
    check(first["digest"] == second["digest"] == sha(canon("приказ", "фыва")) != DIGEST, first["digest"])
    # An answer above the body limit of the executor cannot be confirmed by either route.
    b.post_mode, b.answer = "ok", "x" * 70000
    big_ws = s.workspace("big")
    code, out, _, big = s.spawn(big_ws, "agent.alula.md", cfg)
    s.pending(code, out)
    lost = s.journal(big_ws, big)
    check(lost.endswith("done agent-1 lost agent-transport\n"), lost)
    code, out, _ = s.run(["resume", big], big_ws)
    s.pending(code, out)
    check(len(b.posts) == 4 and s.journal(big_ws, big) == lost, "an oversized answer was resubmitted")


def shared_id(s):
    """Observed, not endorsed: the key carries the instance id and no directory."""
    b = s.broker
    cfg = s.config(s.authority(LEGACY))
    one, two = s.workspace("one"), s.workspace("two")
    b.post_mode, b.get_mode = "ok", "ok"
    for ws in (one, two):
        code, out, err = s.run(["prepare", str(fixture / "agent.alula.md"), "--id", "shared",
                                "--registry", str(fixture / "registry.md"), "--config", str(cfg), "--input", "input"], ws)
        check(code == FINISHED, (code, out, err))
    code, out, _ = s.run(["resume", "shared"], one)
    s.finished(code, out, "verified")
    code, out, _ = s.run(["resume", "shared"], two)
    s.finished(code, out, "verified")
    check(len(b.posts) == 2 and b.posts[0]["key"] == b.posts[1]["key"] == key_of("shared", "agent-1")
          and b.effects == 1, (b.posts, b.effects))
    print("note: two directories with one prepared id share the key; the second replays the first answer")


def manifest(s):
    b = s.broker
    cfg = s.config(s.authority(MANIFEST))
    ws = s.workspace("w")
    b.post_mode, b.get_mode = "ok", "ok"
    code, out, err, inst = s.spawn(ws, "steps.alula.md", cfg)
    if code == REFUSED and b.posts == []:
        # The legacy parser reads the manifest as a grant without instruction and input.
        return "the CLI refuses the multi-request grant before the broker is asked"
    s.finished(code, out, "verified|verified")
    spawn, tell = b.posts
    check(spawn["key"] == key_of(inst, "agent-1") and tell["key"] == key_of(inst, "agent-2"), b.posts)
    check(spawn["request"] == dict(instruction="spawn", input="a") and tell["request"] == dict(instruction="tell", input="b"),
          b.posts)
    check(spawn["digest"] == sha(canon("spawn", "a")) and tell["digest"] == sha(canon("tell", "b")),
          ("digest of a manifest request", spawn["digest"], tell["digest"]))
    lost = s.resume(ws, inst)
    check(lost == (FINISHED, out, "") and len(b.posts) == 2, "replay asked the broker")
    b.post_mode, b.get_mode = "drop_first", "miss"
    code, out, _, inst = s.spawn(ws, "steps.alula.md", cfg)
    s.pending(code, out)
    k1, k2 = key_of(inst, "agent-1"), key_of(inst, "agent-2")
    check([p["key"] for p in b.posts[-2:]] == [k1, k2] and [p["digest"] for p in b.posts[-2:]] == [spawn["digest"], tell["digest"]],
          "fingerprint changed under recovery")
    code, out, _ = s.resume(ws, inst)
    s.pending(code, out, "agent-2")
    check(b.gets == [k2] and len(b.posts) == 4, (b.gets, b.posts))
    b.get_mode = "wrong_digest"
    code, out, _ = s.resume(ws, inst)
    s.pending(code, out, "agent-2")
    b.restart()
    b.get_mode = "ok"
    code, out, _ = s.resume(ws, inst)
    s.finished(code, out, "verified|verified")
    check(b.gets == [k2] * 3 and len(b.posts) == 4, (b.gets, len(b.posts)))
    if os.environ.get("AGENT039_VERBOSE"):
        print("observed manifest digests", spawn["digest"], tell["digest"])


def main():
    print(f"alula {cli} | {subprocess.run([str(cli), 'version'], capture_output=True).stdout.decode().strip()}")
    section("lost reply, empty and lost lookups, broker restart, replay and stable key fingerprint", lost_reply_restart)
    section(f"{len(WRONG_LOOKUPS)} wrong lookup receipts leave the instance unknown", wrong_receipts)
    section(f"{len(WRONG_POSTS)} wrong POST receipts reconcile by one lookup", wrong_post_receipts)
    section("lost denial reply, refusal recorded once, no provider effect", denial)
    section("CLI killed inside the POST: intend and admit only, one effect, lookup resolves", crash_during_post)
    section("broker absent at start: unknown without a send, no resubmission, new instance new key", broker_down)
    section("independent instances: own keys, cross receipt refused, one owner", independent)
    section("two requests of one party: the stop holds the second, then it is sent once", chain)
    section("grant file changed between start and resume: no lookup asked, restored grant resolves", grant_changes)
    section("answer fidelity, non-ASCII request, oversized answer", answer_fidelity)
    section("one prepared id in two directories (observed)", shared_id)
    section("multi-request grant spawn/tell", manifest)


main()
