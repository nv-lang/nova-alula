"""Local Raft leadership and replay proof. Arguments: REPLICA ORACLE NEW_DISK_DIRECTORY.

Every RPC starts a new replica process, so each read is a restore from disk.
The image codec and the register replay below are written from the documented
v3 format and do not share code with the raft package. ORACLE is a Nova build
of recovery.nv from that package; both replays must agree on every read.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

replica, oracle, disk = (Path(arg).resolve() for arg in sys.argv[1:])
disk.mkdir(mode=0o700)
for name in "ABC":
    (disk / name).mkdir(mode=0o700)
(disk / "_oracle").mkdir()
calls = 0


def check(label, condition):
    if not condition:
        raise SystemExit(f"FAIL {label}")


def rpc(node, method, payload=""):
    global calls
    calls += 1
    out = subprocess.run(
        [replica, str(disk / node), node, method, payload],
        stdout=subprocess.PIPE, check=True, timeout=30,
    ).stdout
    assert out.endswith(b"\n")
    return out[:-1].decode()


def encode(image):
    body = "v3|{node}|{term}|{vote}|{committed}|{group}|ABC|{index}|{snap_term}|{count}".format(
        count=len(image["records"]), **image,
    )
    for record in image["records"] + image["entries"]:
        body += "|" + record
    return body + "|" + hashlib.sha256(body.encode()).hexdigest()


def parse(raw):
    fields = raw.split("|")
    body, digest = fields[:-1], fields[-1]
    check("image checksum", hashlib.sha256("|".join(body).encode()).hexdigest() == digest)
    check("image header", body[0] == "v3" and body[1] in "ABC" and body[5] == "lab" and body[6] == "ABC")
    image = {
        "node": body[1], "term": int(body[2]), "vote": body[3], "committed": int(body[4]),
        "group": body[5], "index": int(body[7]), "snap_term": int(body[8]),
    }
    count = int(body[9])
    image["records"], image["entries"] = body[10:10 + count], body[10 + count:]
    check("image bounds", 0 <= count <= image["index"] and len(image["entries"]) <= 256
          and image["index"] <= image["committed"] <= image["index"] + len(image["entries"]))
    return image


def image(source, **change):
    return {**source, "records": list(source["records"]), "entries": list(source["entries"]), **change}


def read(node):
    return parse(rpc(node, "read"))


def send(node, leader):
    """A leader pushes its whole image to node. Returns the stored image or the refusal."""
    reply = rpc(node, "append", encode(leader))
    if reply == "halt" or reply.startswith("no:"):
        return reply
    stored = parse(reply)
    check("append echoes node", stored["node"] == node)
    return stored


def elect(candidate, voters):
    """Virtual time: one candidate times out, votes for itself, then asks voters in order."""
    old = read(candidate)
    request = image(old, term=old["term"] + 1, vote=candidate)
    check("self vote", rpc(candidate, "vote", encode(request)) == "yes")
    role, term = "candidate", request["term"]
    for voter in voters:
        answer = rpc(voter, "vote", encode(request))
        if answer == "halt":
            continue
        granted, seen = answer == "yes", term
        if not granted:
            check("vote refusal format", answer.startswith("no:"))
            seen = int(answer.split(":")[1])
        if seen > term:
            role, term = "follower", seen
            break
        if role == "candidate" and granted:
            role = "leader"
    check(f"{candidate} elected in term {request['term']}", role == "leader")
    leader = read(candidate)
    check("leader term kept", leader["term"] == term and leader["vote"] == candidate)
    return leader


def propose(leader, entry):
    return send(leader["node"], image(leader, entries=leader["entries"] + [f"{leader['term']}:{entry}"]))


def commit(leader, proposal, peer):
    """A decision needs the durable leader entry and one same-term answer."""
    ack = send(peer, proposal)
    check("quorum needs the same term", not isinstance(ack, str) and ack["term"] == proposal["term"])
    end = proposal["index"] + len(proposal["entries"])
    check("quorum needs the full prefix", ack["index"] + len(ack["entries"]) >= end
          and ack["entries"][: len(proposal["entries"])] == proposal["entries"]
          and ack["records"] == proposal["records"])
    return send(leader["node"], image(proposal, committed=end))


def command_key(entry):
    _, body = entry.split(":", 1)
    if body.startswith(":"):
        target, rest = body[1:].split(":", 1)
    else:
        target, rest = "", body
    return f"{target}:{rest.split(':', 1)[0]}"


def confirmed(state):
    """Snapshot records plus the tail up to the commit index; first input per command, no barriers."""
    prefix = state["records"] + state["entries"][: state["committed"] - state["index"]]
    seen, records = set(), []
    for entry in prefix:
        key = command_key(entry)
        if key != ":noop" and key not in seen:
            seen.add(key)
            records.append(entry)
    return records


def replay(records, instance):
    """Register of one instance from committed commands. Covers only what this proof writes."""
    state = {"revision": 0, "value": "", "receipts": []}
    for entry in records:
        _, body = entry.split(":", 1)
        target, rest = (body[1:].split(":", 1) if body.startswith(":") else ("", body))
        if target != instance:
            continue
        fields = rest.split(":")
        name, expected, record = fields[0], int(fields[1]), fields[2]
        if len(fields) == 4:
            # A guarded record that is not a four-part operation changes nothing.
            check("guarded record shape", fields[3] == "guard" and "~" not in record)
            result = "fenced" if state["revision"] == expected else f"stale/{state['revision']}"
        elif state["revision"] == expected:
            state["revision"] += 1
            state["value"] = record
            result = f"applied/{state['revision']}/{record}"
        else:
            result = f"stale/{state['revision']}"
        state["receipts"].append((name, expected, record, result, len(fields) == 4))
    return state


def lookup(state, name, expected, value, guarded):
    if name == "noop":
        return "reserved"
    for receipt in state["receipts"]:
        if receipt[0] != name:
            continue
        if receipt[4] != guarded or receipt[1] != expected or receipt[2] != value:
            return "conflict"
        return receipt[3]
    return "unknown"


agreements = 0


def register(node, instance, *queries):
    """Read one journal and replay it here and in Nova. A query is id, expected revision, value, guarded."""
    global agreements
    raw = rpc(node, "read")
    state = replay(confirmed(parse(raw)), instance)
    path = disk / "_oracle" / f"{node}-{calls}.image"
    path.write_text(raw)
    out = subprocess.run(
        [oracle, str(path), instance, *(f"{q[0]}|{q[1]}|{q[2]}|{'guard' if q[3] else 'legacy'}" for q in queries)],
        stdout=subprocess.PIPE, check=True, timeout=30,
    ).stdout.decode()
    expected = f"register|{state['revision']}|{state['value']}|{len(state['receipts'])}\n"
    for query in queries:
        expected += f"{query[0]}|{lookup(state, *query)}\n"
    check(f"{node} python replay equals Nova replay", out == expected)
    agreements += 1
    # Keyed by id, expected revision and value: one id is asked with several inputs.
    return {**{q[:3]: lookup(state, *q) for q in queries}, "revision": state["revision"]}



CALL = ("call-1", 0, "opening", False)
LOST = ("call-2", 0, "unconfirmed", False)


def receipts(node, *extra):
    """Receipts that must survive every leadership change."""
    got = register(node, "", CALL, LOST, *extra)
    check(f"{node} original receipt", got[CALL[:3]] == "applied/1/opening")
    check(f"{node} unconfirmed entry unknown", got[LOST[:3]] == "unknown")
    return got


for name in "ABC":
    check("fresh journal", rpc(name, "init") == "ready")
    check("second init refused", rpc(name, "init") == "halt")
check("empty start", all(read(n)["term"] == 0 and read(n)["committed"] == 0 for n in "ABC"))
print("PASS init: three fresh journals on a new disk, second init refused")

# Term 1. A commits one call with B, C receives it, then A alone writes an entry nobody confirmed.
first = elect("A", ["B"])
proposal = propose(first, "call-1:0:opening")
committed = commit(first, proposal, "B")
check("committed index 1", committed["committed"] == 1 and len(committed["entries"]) == 1)
check("follower C caught up", send("C", committed)["committed"] == 1)
alone = propose(committed, "call-2:0:unconfirmed")
check("uncommitted stays local", alone["committed"] == 1 and len(alone["entries"]) == 2)
receipts("A")
print("PASS term 1: A elected, call-1 committed by A and B, C caught up, call-2 only on A")

# Term 2. A is silent. C and B form a majority.
second = elect("C", ["B"])
check("higher term", second["term"] == 2 and second["committed"] == 1)
before = {n: rpc(n, "read") for n in "BC"}
check("stale leader refused by B", send("B", alone) == "no:2")
check("stale leader refused by C", send("C", alone) == "no:2")
forged = image(alone, committed=2)
check("stale commit refused by B", send("B", forged) == "no:2")
check("stale commit refused by C", send("C", forged) == "no:2")
check("B and C journals unchanged", {n: rpc(n, "read") for n in "BC"} == before)
silent = read("A")
check("old leader unaware", silent["term"] == 1 and silent["entries"] == alone["entries"])
barrier = commit(second, propose(second, "noop:0:-"), "B")
check("barrier committed at 2", barrier["committed"] == 2 and barrier["entries"][1] == "2:noop:0:-")
check("B follows the new leader", send("B", barrier)["committed"] == 2)
print("PASS leadership change: C elected in term 2 without A, stale leader image and forged commit refused")

# A returns. Its unconfirmed term-1 entry yields to the term-2 barrier.
healed = send("A", barrier)
check("A takes the new term", healed["term"] == 2 and healed["committed"] == 2)
check("A drops only the unconfirmed entry", healed["entries"] == barrier["entries"])
for name in "ABC":
    receipts(name)
print("PASS healing: A replaces the unconfirmed term-1 entry and keeps the committed one; replays agree")

# The same receipts under the new leader.
repeat = commit(barrier, propose(barrier, "call-1:0:opening"), "B")
conflict = commit(repeat, propose(repeat, "call-1:0:changed"), "B")
third = commit(conflict, propose(conflict, "call-3:1:after"), "B")
final = commit(third, propose(third, "call-4:0:late"), "B")
check("six entries committed", final["committed"] == 6 and len(final["entries"]) == 6)
check("A and B follow again", [send(n, final)["entries"] for n in "AB"] == [final["entries"]] * 2)
for name in "ABC":
    got = receipts(name, ("call-3", 1, "after", False), ("call-4", 0, "late", False))
    changed = register(name, "", ("call-1", 0, "changed", False))[("call-1", 0, "changed")]
    check(f"{name} changed input conflicts", changed == "conflict")
    check(f"{name} new value applied once",
          got[("call-3", 1, "after")] == "applied/2/after" and got[("call-4", 0, "late")] == "stale/2")
print("PASS replay after change: repeated call-1 is its original receipt, changed input conflicts, call-3 applied once")

# A leader image cannot rewrite the committed prefix even in its own term.
bogus = {"node": "C", "term": 2, "vote": "C", "committed": 2, "group": "lab", "index": 0,
         "snap_term": 0, "records": [], "entries": ["2:call-9:0:bogus", "2:noop:0:-"]}
untouched = {n: rpc(n, "read") for n in "ABC"}
for name in "ABC":
    check("bogus prefix refused", send(name, bogus) == "no:2")
check("no journal changed", {n: rpc(n, "read") for n in "ABC"} == untouched)
print("PASS committed prefix: a same-term image over committed entries is refused on A, B, C")

# Actual CallDeadline limit. The journal carries named guarded commands, but the
# register knows no opening, boundary or Expiring state.
third_term = elect("B", ["C"])
check("third term", third_term["term"] == 3)
due = commit(third_term, propose(third_term, ":due:expire:0:100:guard"), "C")
check("all three receive the decision", all(send(n, due)["committed"] == due["committed"] for n in "ABC"))
for name in "ABC":
    got = register(name, "due", ("expire", 0, "100", True))
    check(f"{name} deadline command fenced",
          got[("expire", 0, "100")] == "fenced" and got["revision"] == 0)
    receipts(name)
before = rpc("A", "read")
check("replica has no deadline method", all(rpc("A", method, "0") == "halt" for method in ["expire", "due", "deadline"]))
check("unknown method leaves the journal", rpc("A", "read") == before)
print("PASS CallDeadline limit: an expire command through Raft is fenced at revision 0 on A, B, C; no deadline method")

print(f"PASS local raft recovery: {calls} process RPCs, {agreements} independent replays agree with Nova")
