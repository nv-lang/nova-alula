"""Linux-only, deterministic cut points for the GitLabStand create operation."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import signal
import sqlite3
import sys
import tempfile

from crash import (Instance, Receiver, ISSUES, TOKEN, TITLE, TIMEOUT, concurrent_resumes,
                   counts, digest, fixture, outcome, unknown)

CASES = ("before-send", "before-commit", "after-commit", "lost-reply", "success", "rollback-control")


class CutReceiver(Receiver):
    def do_POST(self):
        server = self.server
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if (self.path != ISSUES or self.headers.get("Authorization") != "Bearer " + TOKEN
                or body != server.expected_body):
            self.send_error(400)
            return
        # The arrival survives even if the application transaction never commits.
        with closing(sqlite3.connect(server.ledger)) as db, db:
            db.execute("INSERT INTO requests VALUES ('POST', ?)", (self.path,))
        if server.case != "before-commit":
            with closing(sqlite3.connect(server.ledger)) as db, db:
                db.execute("INSERT INTO issues (title) VALUES (?)", (TITLE,))
        server.accepted.set()
        if server.case in ("before-commit", "after-commit"):
            server.release.wait(TIMEOUT)
        self.close_connection = True
        if server.case == "success":
            response = json.dumps(dict(iid=457, project_id=42, title=TITLE)).encode()
            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)


def single_effect(observed):
    if observed != (1, 0, 1):
        raise AssertionError(f"expected one POST, no lookup, one issue, got {observed}")


def run(cli, root, server, ca, case):
    server.case = case
    actor = Instance(cli, root / "caller", server, ca)
    state = actor.cwd / ".alula"
    journal = state / "sample/inst.journal"
    assert counts(server) == (0, 0, 0) and not journal.exists()
    if case == "before-send":
        # A pinned grant was withdrawn after durable prepare, before resume.
        actor.binding.write_bytes(actor.binding.read_bytes() + b"\n")
        for _ in range(2):
            code, text = actor.run()
            assert code == 1 and "binding changed" in text
        assert counts(server) == (0, 0, 0) and not journal.exists()
        return 0, "denied"
    if case == "rollback-control":
        shutil.copytree(state, root / "old")
    if case in ("before-commit", "after-commit"):
        with actor.resume() as child:
            assert server.accepted.wait(10) and child.poll() is None
            assert not server.release.is_set()
            assert counts(server) == (1, 0, int(case == "after-commit"))
            assert journal.read_text().splitlines() == ["intend gitlab-1", "admit gitlab-1"]
            child.kill()
            assert outcome(child)[0] == -signal.SIGKILL
        server.release.set()
    else:
        first = actor.run()
        if case == "success":
            assert first[0] == 0 and "457" in first[1], first
        else:
            assert unknown(first)
    if case == "rollback-control":
        # Mutant: restore a stale image predating admission. Keep both journals.
        single_effect(counts(server))
        state.rename(root / "committed")
        (root / "old").rename(state)
        assert unknown(actor.run())
        assert counts(server) == (2, 0, 2)
        try:
            single_effect(counts(server))
        except AssertionError:
            for image in [root / "committed", state]:
                assert (image / "sample/inst.journal").read_text().splitlines().count("admit gitlab-1") == 1
            return 2, "duplicate-detected"
        raise AssertionError("rollback mutant escaped detection")

    def expected(result):
        return result == first if case == "success" else unknown(result)

    raced = concurrent_resumes(actor)
    assert any(expected(r) for r in raced)
    assert all(expected(r) or (r[0] == 1 and "already owned" in r[1]) for r in raced)
    assert expected(actor.run())
    lines = journal.read_text().splitlines()
    assert lines.count("intend gitlab-1") == lines.count("admit gitlab-1") == 1
    if case == "before-commit":
        assert counts(server) == (1, 0, 0)
    else:
        single_effect(counts(server))
    return 1, "finished" if case == "success" else "unknown"


def main():
    if not __debug__:
        sys.exit("assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("--case", choices=CASES)
    args = parser.parse_args()
    cli = args.cli.resolve(strict=True)
    identity = digest(cli)
    for case in ([args.case] if args.case else CASES):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            with fixture(root, CutReceiver) as (server, ca):
                admits, status = run(cli, root, server, ca, case)
                posts, reads, effects = counts(server)
                assert digest(cli) == identity
                print(json.dumps(dict(case=case, cli_sha256=identity, outcome=status,
                                      admissions=admits, posts=posts, reads=reads, issues=effects)), flush=True)


if __name__ == "__main__":
    main()
