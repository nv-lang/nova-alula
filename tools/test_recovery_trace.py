"""Protocol fixtures only, without invoking Vela."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import unittest

check = runpy.run_path(str(Path(__file__).with_name("check_recovery_trace.py")))["check"]


def encode(value):
    return json.dumps(value, sort_keys=True).encode()


class Trace(unittest.TestCase):
    def exercise(self, name, sequence):
        steps = [dict(point=p, slot=2, generation=g, before=b, after=a,
                      outcome="ack", wake_source=w) for p, g, b, a, w in sequence]
        ids = dict(run_id="r", attempt_id="a")
        m = encode(dict(**ids, version=1, profile="fixture", scenario=name, workers=2,
                        source="a"*40, submodules={}, tools={"fixture": "1"},
                        seed=0, model={"clock": "virtual"}, steps=steps))
        events = [dict(**s, **ids, seq=i, fiber=3, worker=i % 2, monotonic_ns=i, lost=0)
                  for i, s in enumerate(steps)]

        def verify(rows, status=0):
            t = b"".join(encode(row)+b"\n" for row in rows)
            r = encode(dict(**ids, manifest_sha256=sha256(m).hexdigest(),
                            trace_sha256=sha256(t).hexdigest(), exit_code=status))
            return check(m, t, r)

        self.assertEqual(verify(events), len(steps))
        for change in (dict(seq=0), dict(lost=1), dict(worker=2), dict(generation=99),
                       dict(attempt_id="b"), dict(monotonic_ns=-1), dict(outcome="wrong")):
            with self.assertRaises(ValueError):
                verify(events[:-1]+[{**events[-1], **change}])
        with self.assertRaises(ValueError):
            verify(events[:-1])
        with self.assertRaises(ValueError):
            verify(events, 1)

    def test_next_generation(self):
        self.exercise("2184", [("leave", 1, "wait", "blocked", "signal"),
                               ("expire", 1, "blocked", "expired", "clock"),
                               ("register", 2, "expired", "waiting", "host"),
                               ("unblock", 2, "waiting", "ready", "signal")])

    def test_wait_publication(self):
        for early in (False, True):
            steps = [("predicate", 1, "running", "checked", "host")]
            if early:
                steps.append(("wake", 1, "checked", "pending", "signal"))
            steps.append(("publish", 1, "pending" if early else "checked", "wait", "host"))
            if not early:
                steps.append(("wake", 1, "wait", "wait", "signal"))
            steps.append(("recheck", 1, "wait", "ready", "host"))
            self.exercise("2023", steps)


if __name__ == "__main__":
    unittest.main()
