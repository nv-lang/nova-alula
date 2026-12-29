"""Read a private, quiescent instance. Print only step numbers and event classes."""
import argparse
import json
from pathlib import Path


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError()
    return obj


def parse(raw):
    obj = json.loads(raw, object_pairs_hook=unique)
    if type(obj) is not dict:
        raise ValueError()
    return obj


def explain(folder, step):
    snapshot = folder / "inst.snapshot"
    events = folder / "inst.events"
    raw = snapshot.read_bytes()
    log = events.read_bytes()
    envelope = parse(raw)
    state = parse(envelope["data"])
    high = envelope["step"]
    if type(high) is not int or state["step"] != high or step < 1:
        raise ValueError()
    if not log.endswith(b"\n") or step > high:
        return {"gap": "incomplete journal or uncommitted step"}, 3
    rows = [parse(line) for line in log.splitlines()]
    if snapshot.read_bytes() != raw or events.read_bytes() != log:
        return {"gap": "instance changed"}, 3
    if any(row["trace"] != state["trace"] or type(row["step"]) is not int
           or not 1 <= row["step"] <= high for row in rows):
        return {"gap": "foreign trace or uncommitted tail"}, 3
    if len({r["step"] for r in rows}) != high:
        return {"gap": "missing step"}, 3
    pins = [r["event"]["params"] for r in rows if r["event"]["code"] == "instance_pinned"]
    if len(pins) != 1 or any(pins[0][k] != state["pins"][k + "_id"] for k in ("artifact", "contract")):
        return {"gap": "pin mismatch"}, 3
    hits = [(i, r) for i, r in enumerate(rows)
            if r["step"] == step and r["event"]["code"] == "event_accepted"]
    if len(hits) != 1:
        return {"gap": "missing or ambiguous acceptance"}, 3
    index, event = hits[0]
    result = {"accepted_at": step, "line": index + 1}
    request = event["request"]
    if not request:
        return result, 0
    chain = [(i, row) for i, row in enumerate(rows[:index]) if row["request"] == request]
    for code in ("request_ordered", "request_sent"):
        found = [(i, row) for i, row in chain if row["event"]["code"] == code]
        if len(found) != 1:
            return dict(result, gap="missing or ambiguous " + code), 3
        i, row = found[0]
        if row["step"] > step or (code == "request_sent" and
                (i + 1 <= result["request_ordered"]["line"] or row["step"] < result["request_ordered"]["step"])):
            return dict(result, gap="inconsistent order"), 3
        result[code] = {"line": i + 1, "step": row["step"]}
    return result, 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("instance", type=Path)
    parser.add_argument("--step", type=int, required=True)
    args = parser.parse_args()
    try:
        report, code = explain(args.instance, args.step)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        report, code = {"gap": "invalid or unavailable evidence"}, 3
    print(json.dumps(report))
    raise SystemExit(code)
