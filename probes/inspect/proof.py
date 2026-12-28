"""Exercise the CLI in a private working directory and check for filesystem writes."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


PROBE = Path(__file__).resolve().parent
MACHINE = PROBE.parents[1] / "examples" / "retry.alula.md"


def main(cli):
    cli = Path(cli).resolve()
    with tempfile.TemporaryDirectory(dir=PROBE.parents[1]) as tmp:
        work = Path(tmp)
        snap = work / "snapshot.json"
        event = work / "event.json"
        snap.write_bytes((PROBE / "snapshot.json").read_bytes())
        event.write_bytes((PROBE / "start.json").read_bytes())

        def run(*args, expected=0, machine=MACHINE):
            files = {path: path.read_bytes() for path in work.iterdir()}
            proc = subprocess.run(
                [str(cli), "inspect", str(machine), str(snap), str(event), *args],
                cwd=work, capture_output=True, text=True, timeout=30,
            )
            assert proc.returncode == expected, (proc.returncode, proc.stderr)
            assert set(work.iterdir()) == set(files)
            assert all(path.read_bytes() == contents for path, contents in files.items())
            return proc

        first = json.loads(run("--json").stdout)
        assert first["before"] == json.loads(snap.read_text())
        assert first["transition"] == "go"
        assert first["after"]["state"] == "Ask" and first["after"]["started"]
        assert first["matched_rows"] == []
        assert first["planned_orders"] == [
            {"kind": "send", "party": "agent", "input": "the question", "idle_term": 5000},
            {"kind": "save"},
        ]
        assert json.loads(run("--json").stdout) == first
        assert json.loads(run("--json", machine=MACHINE.with_suffix(".json")).stdout) == first

        snap.write_text(json.dumps({"state": first["after"], "step": 1}))
        event.write_text('{"kind":"expired","name":"timeout","request":"agent-1"}')
        timeout = json.loads(run("--json").stdout)
        assert timeout["matched_rows"] == ["Ask#2"]
        assert [p["kind"] for p in timeout["planned_orders"]] == ["journal", "send", "save"]

        event.write_text(json.dumps({
            "kind": "answered", "name": "answer", "request": "agent-1", "input": "yes",
            "step": 2, "at": 1100,
        }))
        answer = json.loads(run("--json").stdout)
        assert answer["matched_rows"] == ["Ask#1"]
        assert answer["after"]["state"] == "Review"
        assert [p["kind"] for p in answer["planned_orders"]] == ["journal", "save"]

        snap.write_text(json.dumps(answer["after"]))
        event.write_text('{"kind":"input","name":"again"}')
        again = json.loads(run("--json").stdout)
        assert again["matched_rows"] == ["Review#2"]
        assert again["transition"] == "go"
        assert again["after"]["state"] == "Review"
        assert again["before"] != again["after"]
        assert [p["kind"] for p in again["planned_orders"]] == ["journal", "save"]
        assert "Review#2" in run().stdout

        event.write_text('{"kind":"input","name":"accept"}')
        accepted = json.loads(run("--json").stdout)
        assert accepted["matched_rows"] == ["Review#3", "end:Accepted#1"]
        assert accepted["after"]["state"] == "Accepted"
        assert {"kind": "finish", "failure": None, "text": "yes"} in accepted["planned_orders"]

        event.write_text('{"kind":"input","name":"does-not-exist"}')
        stale = json.loads(run("--json").stdout)
        assert stale["transition"] == "stay"
        assert stale["after"] == stale["before"]
        assert stale["matched_rows"] == []
        assert [p["code"] for p in stale["planned_orders"]] == ["event_unknown"]

        event.write_text('[{"kind":"input","name":"start"}]')
        assert "expected one JSON event object" in run("--json", expected=1).stderr
        event.write_text('{"kind":"input","name":"start","at":"1000"}')
        assert "at must be a nonnegative integer" in run("--json", expected=1).stderr
        event.write_bytes((PROBE / "start.json").read_bytes())
        snap.write_text('{"state":"Missing","started":true,"input":null,"data":null}')
        assert "invalid snapshot for Retry" in run("--json", expected=1).stderr
        assert "unknown option" in run("-o", "report.json", expected=2).stderr
    print("inspect probe passed")


if __name__ == "__main__":
    main(sys.argv[1])
