"""Offline checker for the proposed #192 trace exchange. No Vela commands."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate key")
    return result


def decode(raw):
    obj = json.loads(raw.decode("utf8"), object_pairs_hook=unique,
                     parse_constant=lambda _: require(False, "nonfinite"))
    require(type(obj) is dict, "object required")
    return obj


def check(manifest, trace, receipt):
    m, r = decode(manifest), decode(receipt)
    require(type(m["version"]) is int and m["version"] == 1, "version")
    for field in ("run_id", "attempt_id", "profile", "scenario"):
        require(type(m[field]) is str and m[field], field)
    for field in ("workers", "seed"):
        require(type(m[field]) is int and m[field] >= int(field == "workers"), field)
    for field in ("submodules", "tools", "model"):
        require(type(m[field]) is dict, field)
    require(m["tools"] and m["model"], "missing configuration")
    for pin in [m["source"], *m["submodules"].values()]:
        require(re.fullmatch("[a-f0-9]{40}", pin), "source pin")
    require(r == dict(run_id=m["run_id"], attempt_id=m["attempt_id"],
                      manifest_sha256=sha256(manifest).hexdigest(),
                      trace_sha256=sha256(trace).hexdigest(), exit_code=0)
            and type(r["exit_code"]) is int, "receipt conflict")
    expected = m["steps"]
    require(type(expected) is list and expected and trace.endswith(b"\n"), "partial trace")
    lines = trace[:-1].split(b"\n")
    require(len(lines) == len(expected), "step count")
    clock = -1
    for seq, (raw, planned) in enumerate(zip(lines, expected)):
        e = decode(raw)
        for key in ("run_id", "attempt_id"):
            require(e[key] == m[key], key)
        for key in ("seq", "slot", "generation", "fiber", "worker", "monotonic_ns", "lost"):
            require(type(e[key]) is int and e[key] >= 0, key)
        require(e["seq"] == seq and not e["lost"], "gap")
        require(e["worker"] < m["workers"] and e["monotonic_ns"] >= clock, "worker or clock")
        clock = e["monotonic_ns"]
        for key in ("point", "before", "after", "wake_source", "outcome"):
            require(type(e[key]) is str and e[key], key)
        require(all(type(planned[k]) is type(e[k]) and planned[k] == e[k]
                    for k in ("point", "slot", "generation", "before", "after", "outcome", "wake_source")),
                f"divergence at step {seq}")
    return len(lines)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("expected manifest.json steps.jsonl receipt.json")
    try:
        print("verified steps", check(*(Path(p).read_bytes() for p in sys.argv[1:])))
    except FileNotFoundError:
        print("Unknown: reconcile missing evidence")
        sys.exit(3)
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
        sys.exit(f"invalid recovery evidence: {error}")
