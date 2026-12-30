"""Check structured verdicts using mutations of two shipped machines.

Task 196: the missing handler, the handler under a condition and the non-goal recovery
cycle, every one through the CLI with a negative control."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

verify_progress = Path(__file__).resolve().parents[1] / "verify" / "retry-progress.json"

cli = Path(sys.argv[1]).resolve(strict=True)
examples = Path(__file__).resolve().parents[2] / "examples"


def trial(directory, source, state, status, missing=""):
    machine = directory / "case.alula.md"
    machine.write_text(source, encoding="utf-8")
    args = [cli, "coverage", machine, "--json"]
    result = subprocess.run(args, cwd=directory, capture_output=True, timeout=30)
    assert result.returncode == {"verified": 0, "violation": 1, "unproven": 3}[status], result
    data = json.loads(result.stdout)
    assert data["status"] == status, data
    assert any(row["state"] == state and row["status"] == status
               and missing in row["detail"] for row in data["checks"]), data
    assert result.stdout == subprocess.run(args, cwd=directory, capture_output=True,
                                           timeout=30).stdout
    print("PASS", state, status, missing)


with tempfile.TemporaryDirectory() as tmp:
    directory = Path(tmp)
    for name in ("registry.md", "journal.md"):
        if (examples / name).exists():
            (directory / name).write_bytes((examples / name).read_bytes())
    verdict = (examples / "verdict.alula.md").read_text(encoding="utf-8")
    extended = verdict.replace("  | Unsure\n", "  | Unsure\n  | NeedFile\n")
    trial(directory, verdict, "Judge", "verified")
    trial(directory, extended, "Judge", "violation", "NeedFile")
    repaired = extended.replace("| response: Unsure |",
                                "| response: NeedFile | | | Doubt |\n| response: Unsure |")
    trial(directory, repaired, "Judge", "verified")
    router = (examples / "router.alula.md").read_text(encoding="utf-8")
    trial(directory, router, "Pick", "verified")
    trial(directory, router.replace("Mode enum A | B", "Mode enum A | B | Extra"),
          "Pick", "violation", "Extra")
    partial = "\n".join(line for line in router.splitlines() if not line.startswith("| else |"))
    gap = partial.replace("size < 100", "size > 10")
    trial(directory, gap, "Measure", "violation", "size = 10")
    trial(directory, gap.replace("size > 10", "size >= 10"), "Measure", "verified")
    trial(directory, gap.replace("size > 10", "10 <= size"), "Measure", "verified")
    trial(directory, gap.replace("size > 10", "size != 10"), "Measure", "violation", "size = 10")
    trial(directory, gap.replace("size < 10", "size < 9223372036854775807")
          .replace("size > 10", "size > 9223372036854775807"),
          "Measure", "violation", "size = 9223372036854775807")
    trial(directory, gap.replace("size > 10", "size > 10 && size < 20"), "Measure", "unproven")


# Task 196. One appeal to an agent whose result is the variant Outcome { Done, Retry, Fail }.
def crt_machine(rows, common=()):
    return {"kind": "machine", "alula_version": "0.38", "machine": "Crt", "revision": 1,
            "title": "Crt",
            "types": {"variants": [{"name": "Outcome", "cases": [{"name": "Done"}, {"name": "Retry"},
                                                                   {"name": "Fail"}]}]},
            "data": [], "parties": [{"name": "agent", "id": "agent", "kind": "agent", "result": "Outcome",
                                     "counter": "agent_attempt"}],
            "initial": "Ask", "common_events": list(common),
            "states": [{"name": "Ask", "kind": "appeal", "reads": [], "party": "agent", "inputs": [],
                        "accept": [], "rows": rows},
                       {"name": "Fin", "kind": "end", "reads": []}],
            "ends": {"result": "str", "rows": [{"state": "Fin", "n": 1, "when": {"op": "lit", "value": True},
                                                "answer": {"kind": "answer", "value": {"op": "lit", "value": ""}}}]}}


def crt_row(n, variant, to="Fin", cond=None):
    row = {"n": n, "event": {"kind": "answer_variant", "variant": variant}, "actions": [], "to": to}
    if cond is not None:
        row["cond"] = cond
    return row


def rows_of(data, status):
    return [row for row in data["checks"] if row["status"] == status]


def crt_trial(directory, machine, status, code, verified, violation, unproven):
    source = directory / "crt.alula.json"
    source.write_text(json.dumps(machine), encoding="utf-8")
    result = subprocess.run([cli, "coverage", source, "--json"], cwd=directory, capture_output=True, timeout=30)
    assert result.returncode == code, result
    data = json.loads(result.stdout)
    assert data["status"] == status and data["scope"] == "forks-and-response-variants", data
    assert all(row["kind"] == "response" and row["state"] == "Ask" for row in data["checks"]), data
    for name, want in (("verified", verified), ("violation", violation), ("unproven", unproven)):
        assert sorted(row["detail"] for row in rows_of(data, name)) == sorted(want), (name, data)
    return data


with tempfile.TemporaryDirectory() as tmp:
    directory = Path(tmp)
    for name in ("registry.md", "journal.md"):
        if (examples / name).exists():
            (directory / name).write_bytes((examples / name).read_bytes())
    done, retry, fail = crt_row(1, "Done"), crt_row(2, "Retry", "@same"), crt_row(3, "Fail")

    # The missing handler: the case without a row of its own and without a common row.
    crt_trial(directory, crt_machine([done, retry]), "violation", 1,
              ["case Done of Outcome: row Ask#1", "case Retry of Outcome: row Ask#2"],
              ["missing case Fail of Outcome: no row of the state and no common event fits it"], [])
    # Control: the third row closes the appeal.
    crt_trial(directory, crt_machine([done, retry, fail]), "verified", 0,
              ["case Done of Outcome: row Ask#1", "case Retry of Outcome: row Ask#2",
               "case Fail of Outcome: row Ask#3"], [], [])
    source = directory / "crt.alula.json"
    # Structural failure coverage is opt-in. The same complete answer table
    # can still drop every failure, or recover through a NoResult row.
    for reasons, expected in [(None, 1), (["NoResult"], 0), ([], 0)]:
        rows = [done, retry, fail]
        if reasons is not None:
            rows.append({"n": 4, "event": {"kind": "failure", "reasons": reasons, "bind": "why"},
                         "actions": [], "to": "Fin"})
        source.write_text(json.dumps(crt_machine(rows)), encoding="utf-8")
        checked = subprocess.run([cli, "coverage", source, "--failures", "--json"],
                                 cwd=directory, capture_output=True, timeout=30)
        assert checked.returncode == expected, checked.stderr
        report = json.loads(checked.stdout)
        assert report["scope"] == "forks-response-variants-and-failures"
        failures = [r for r in report["checks"] if r["kind"] == "failure"]
        assert len(failures) == 11 and all(r["state"] == "Ask" for r in failures)
        assert all(r["status"] == ("violation" if expected else "verified") for r in failures)
        assert any("failure Cancelled:" in r["detail"] for r in failures)
        assert "event timeout" in failures[-1]["detail"]
        assert sum("implicit fallback" in r["detail"] for r in failures) == (10 if reasons else 0)
        if reasons is not None:
            assert all("Ask#4" in r["detail"] for r in failures)
    bad = subprocess.run([cli, "check", source, "--failures"], capture_output=True, timeout=30)
    assert bad.returncode == 2, bad
    guarded = crt_row(3, "Fail", cond={"op": "lit", "value": True})
    source.write_text(json.dumps(crt_machine([done, retry, guarded])), encoding="utf-8")
    result = subprocess.run([cli, "coverage", source, "--json"], cwd=directory, capture_output=True, timeout=30)
    assert result.returncode == 2 and result.stdout == b"", result
    assert b"rows[2].cond: a row of an appeal has no condition" in result.stderr, result

    # The table of the kinds admits only signals as common events, so no common row can close
    # a response variant through the CLI: both the plain and the guarded common answer are
    # an input error (exit 2), the report is not printed.
    whole = {"n": 1, "event": {"kind": "answer"}, "actions": [], "to": "Fin"}
    for common in (whole, dict(whole, cond={"op": "lit", "value": True})):
        source = directory / "crt.alula.json"
        source.write_text(json.dumps(crt_machine([done, retry], [common])), encoding="utf-8")
        result = subprocess.run([cli, "coverage", source, "--json"], cwd=directory, capture_output=True, timeout=30)
        assert result.returncode == 2 and result.stdout == b"" and b"check:" in result.stderr, result

    # Before start an expiration is ignored. The witness must not credit
    # a handler that never ran.
    retry_machine = (examples / "retry.alula.md").read_text(encoding="utf-8")
    (directory / "retry.alula.md").write_text(retry_machine, encoding="utf-8")
    silent = {"label": "silent", "event": {"kind": "expired", "name": "timeout", "request": "agent-1",
                                           "step": 1, "at": 6000}}
    def progress(events, expect):
        scenario = directory / "progress.json"
        scenario.write_text(json.dumps({"initial": "Ask", "accept": ["Accepted"], "events": events}), encoding="utf-8")
        args = [cli, "verify", "retry.alula.md", "--scenario", "progress.json", "--progress", "--repeat", "2", "--json"]
        result = subprocess.run(args, cwd=directory, capture_output=True, timeout=60)
        assert result.returncode == expect[0], result
        data = json.loads(result.stdout)
        assert data["verdict"] == expect[1] and data["progress"] == "all_event_sequences", data
        assert data["cutoff"] == [] and data["evidence"]["identical"] is True and data["evidence"]["repeat"] == 2, data
        runs = data["evidence"]["runs"]
        assert len(runs) == 2 and runs[0] == runs[1], data
        text = subprocess.run(args[:-1], cwd=directory, capture_output=True, timeout=60)
        assert text.returncode == expect[0], text
        for line in expect[2]:
            assert line in text.stdout.decode("utf-8"), (line, text.stdout)
        return data

    data = progress([silent], (1, "violated", ["counterexample (cycle)", "repeat from Ask:",
                                               "silent: stay, rows [], orders [journal]"]))
    example = data["counterexample"]
    assert example["kind"] == "cycle" and example["state"] == "Ask" and example["path"] == [], example
    assert [(e["label"], e["transition"]) for e in example["cycle"]] == [("silent", "stay")], example
    assert data["summary"]["accept"] == 0, data
    assert example["goal_from_cycle"] == "unreachable" and example["escape"] == [], example
    # Control: the shipped scenario reaches the goal, and an ignored event that stays in the appeal
    # is a repeat of the same kind: reported with the goal reached.
    args = [cli, "verify", "retry.alula.md", "--scenario", verify_progress, "--progress", "--repeat", "2", "--json"]
    result = subprocess.run(args, cwd=directory, capture_output=True, timeout=60)
    assert result.returncode == 1, result
    data = json.loads(result.stdout)
    example = data["counterexample"]
    assert example["kind"] == "cycle" and example["state"] == "Ask" and example["path"] == [], data
    assert [(e["label"], e["transition"], e["matched_rows"]) for e in example["cycle"]] == [("answer", "stay", [])], example
    assert data["summary"]["accept"] == 1 and data["evidence"]["identical"] is True, data
    assert example["goal_from_cycle"] == "reachable", example
    assert [e["label"] for e in example["escape"]] == ["start", "answer", "accept"], example
    assert example["length"] == 1, example
    # The first edge exceeds the budget. The second still proves a cycle,
    # but no conclusion about the missing successor is justified.
    cut = subprocess.run(args + ["--budget-states", "1"], cwd=directory, capture_output=True, timeout=60)
    assert cut.returncode == 1, cut
    partial = json.loads(cut.stdout)
    assert partial["cutoff"] == ["states"] and partial["evidence"]["identical"], partial
    witness = partial["counterexample"]
    assert witness["goal_from_cycle"] == "unknown" and witness["escape"] == [], witness
    assert [e["label"] for e in witness["cycle"]] == ["answer"], witness
    # Enter Review through actual steps. Give the same snapshot both an
    # explicit self-loop and a successful exit. Only one row changes.
    controls = json.loads(verify_progress.read_text(encoding="utf-8"))["events"]
    again = {"label": "again", "event": {"kind": "input", "name": "again", "step": 5, "at": 1300}}
    snap = {"state": "Ask", "started": False, "input": None, "data": None}
    for control in controls[:2]:
        (directory / "snapshot.json").write_text(json.dumps(snap), encoding="utf-8")
        (directory / "event.json").write_text(json.dumps(control["event"]), encoding="utf-8")
        step = subprocess.run([cli, "inspect", "retry.alula.md", "snapshot.json", "event.json", "--json"],
                              cwd=directory, capture_output=True, check=True, timeout=30)
        snap = json.loads(step.stdout)["after"]
    assert snap["state"] == "Review", snap
    rule = next(line for line in retry_machine.splitlines() if line.startswith("| signal(again)"))
    scenario = {"start": snap, "accept": ["Accepted"], "events": [again, controls[2]]}
    (directory / "progress.json").write_text(json.dumps(scenario), encoding="utf-8")
    for destination, code in (("same", 1), ("Accepted", 0)):
        replacement = f'| signal(again) |  | journal("review_again") | {destination} |  |'
        (directory / "retry.alula.md").write_text(retry_machine.replace(rule, replacement), encoding="utf-8")
        result = subprocess.run([cli, "verify", "retry.alula.md", "--scenario", "progress.json",
                                 "--progress", "--repeat", "2", "--json"], cwd=directory,
                                capture_output=True, timeout=60)
        assert result.returncode == code, result
        data = json.loads(result.stdout)
        assert data["summary"]["accept"] >= 1 and data["evidence"]["identical"], data
        if code:
            witness = data["counterexample"]
            assert witness["kind"] == "cycle", witness
            assert witness["goal_from_cycle"] == "reachable", witness
            assert [e["label"] for e in witness["escape"]] == ["accept"], witness
            assert [(e["label"], e["matched_rows"]) for e in witness["cycle"]] == [("again", ["Review#2"])], witness
        else:
            assert data["verdict"] == "verified" and data["counterexample"] is None, data
    print("PASS 196: missing handler, conditional handler, recovery cycle")
