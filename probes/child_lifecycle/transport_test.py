import hashlib
import subprocess
from unittest.mock import patch, Mock
import json
import tempfile
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from transport import bb, dispatch, Refused
import work_fixture


class ReadRecovery(unittest.TestCase):
    @patch("transport.shutil.which", return_value="bb")
    @patch("transport.subprocess.run")
    def test_windows_read_failure(self, run, which):
        crash = subprocess.CalledProcessError(0xC0000409, "bb")
        for action in ("get", "list"):
            run.reset_mock()
            run.side_effect = [crash, Mock(stdout=b'{"ok":true}')]
            self.assertEqual(bb(action, "thr_c"), {"ok": True})
            self.assertEqual(run.call_count, 2)
            self.assertEqual(*run.call_args_list)
        for action, error, count in (("archive", crash, 1), ("stop", crash, 1),
                                     ("get", subprocess.CalledProcessError(1, "bb"), 1),
                                     ("list", crash, 2)):
            run.reset_mock()
            run.side_effect = [error, error]
            with self.assertRaises(subprocess.CalledProcessError):
                bb(action, "thr_c")
            self.assertEqual(run.call_count, count)


class Transport(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve(strict=True)
        self.data = dict(projectId="p", threadId="thr_c", parentThreadId="thr_p",
                         environmentId="e", hostId="h", path="/scratch/c",
                         scratchRoot="/scratch", policy="work", accepted=True,
                         merged=True, ticket="t", report="proof",
                         sha256=hashlib.sha256(b"result").hexdigest())
        (self.root / "proof").write_bytes(b"result")
        self.thread = dict(id="thr_c", projectId="p", parentThreadId="thr_p",
                           environmentId="e", workEnvironmentIds=[], deletedAt=None,
                           status="idle", runtime=dict(displayStatus="idle", failure=None),
                           failedTurn=None, queuedMessageCount=0,
                           activeBackgroundAgentCount=0, archivedAt=None)
        self.env = dict(id="e", hostId="h", projectId="p", path="/scratch/c",
                        environmentProviderInstanceKey="thr_c", managed=False,
                        isGitRepo=False, isWorktree=False, additionalPaths=[],
                        workspaceProvisionType="unmanaged")
        self.calls = []
        self.children = []
        self.lose = self.missing = False
        self.git = work_fixture.prepare(self.root, self.data)

    def command(self, action, child):
        self.assertEqual(child, "thr_c")
        if action == "get":
            return dict(thread=self.thread, environment=self.env)
        if action == "list":
            return self.children
        self.calls.append(action)
        if action == "archive":
            self.thread["archivedAt"] = 7
            if self.lose:
                raise TimeoutError()
            return dict(ok=True, threadId=child, archivedAt=7, alreadyArchived=False,
                        archivedThreadIds=[child])
        self.assertEqual(action, "stop")
        if self.lose:
            raise TimeoutError()
        return dict(ok=True, threadId=child, progress="complete", status="idle")

    def invoke(self, op):
        (self.root / "t.json").write_text(json.dumps(self.data))
        return dispatch(op, "t", self.root, "h", self.command, lambda p: self.missing)

    def test_flags_alone_are_not_evidence(self):
        del self.data["work"]
        with self.assertRaises(Refused):
            self.invoke("archive")
        self.assertEqual(self.calls, [])

    def test_wrong_work(self):
        work = self.data["work"]
        for key, wrong in [("reviewer", "thr_c"), ("reviewer", "thr_p"),
                           ("branch", "foreign"), ("artifact", "0"*64),
                           ("receipt", "0"*64), ("patch", "0"*64),
                           ("reviewSnapshot", "0"*64), ("evidence", "0"*64)]:
            old = work[key]
            work[key] = wrong
            with self.subTest(key=key), self.assertRaises(Refused):
                self.invoke("archive")
            work[key] = old
        verdict = self.root / "t.accept"
        verdict.write_bytes(verdict.read_bytes().replace(b"ACCEPT", b"REJECT"))
        with self.assertRaises(Refused):
            self.invoke("archive")
        self.assertEqual(self.calls, [])

    def test_not_merged(self):
        self.git("reset", "--soft", self.data["work"]["base"])
        with self.assertRaises(Refused):
            self.invoke("archive")
        self.assertEqual(self.calls, [])

    def test_receipts_and_replay(self):
        for op in ("archive", "stop") * 2:
            self.assertEqual(self.invoke(op), op + ":t")
        with self.assertRaises(Refused):
            self.invoke("verify")
        self.missing = True
        self.assertEqual(self.invoke("verify"), "verify:t")
        (self.root / "proof").write_bytes(b"changed")
        with self.assertRaises(Refused):
            self.invoke("verify")
        self.assertEqual(self.calls, ["archive", "stop"])

    def test_scratch_returns(self):
        self.invoke("archive")
        self.invoke("stop")
        missing = iter([True, False])
        with self.assertRaisesRegex(Refused, "scratch returned"):
            dispatch("verify", "t", self.root, "h", self.command, lambda p: next(missing))
        self.assertEqual(self.calls, ["archive", "stop"])

    def test_lost_archive(self):
        self.lose = True
        with self.assertRaises(TimeoutError):
            self.invoke("archive")
        for op in ("archive", "stop", "verify"):
            with self.assertRaises(Refused):
                self.invoke(op)
        self.assertEqual(self.calls, ["archive"])

    def test_changed_receiver_at_stop(self):
        self.invoke("archive")
        def change(action, child):
            receipt = self.command(action, child)
            if action == "stop":
                self.thread["queuedMessageCount"] = 1
            return receipt
        with self.assertRaises(Refused):
            dispatch("stop", "t", self.root, "h", change)
        self.thread["queuedMessageCount"] = 0
        with self.assertRaises(Refused):
            self.invoke("stop")
        self.assertEqual(self.calls, ["archive", "stop"])

    def test_wrong_predecessor_and_checked_path(self):
        self.invoke("archive")
        self.missing = True
        with self.assertRaises(Refused):
            self.invoke("verify")
        self.invoke("stop")
        observed = []
        def absent(path):
            observed.append(path)
            return True
        dispatch("verify", "t", self.root, "h", self.command, absent)
        self.assertEqual(observed, ["/scratch/c", "/scratch/c"])
        (self.root / ".t.stop").write_text("wrong:7")
        for op in ("verify", "stop"):
            with self.assertRaises(Refused):
                self.invoke(op)
        self.assertEqual(self.calls, ["archive", "stop"])

    def test_nested_child(self):
        self.children.append(dict(id="thr_other"))
        with self.assertRaises(Refused):
            self.invoke("archive")
        self.assertEqual(self.calls, [])

    def test_changed_ticket(self):
        self.invoke("archive")
        self.data["policy"] = "review"
        with self.assertRaises(Refused):
            self.invoke("stop")
        self.assertEqual(self.calls, ["archive"])

    def test_lost_stop(self):
        self.invoke("archive")
        self.lose = True
        with self.assertRaises(TimeoutError):
            self.invoke("stop")
        with self.assertRaises(Refused):
            self.invoke("stop")
        self.assertEqual(self.calls, ["archive", "stop"])

    def test_refuse_before_effect(self):
        for target, key, bad in [
            (self.data, "accepted", False), (self.data, "merged", False),
            (self.data, "sha256", "bad"), (self.data, "scratchRoot", "/"),
            (self.env, "path", "/scratch/other"), (self.env, "managed", True),
            (self.env, "isWorktree", True), (self.env, "hostId", "other"),
            (self.thread, "parentThreadId", "other"), (self.thread, "status", "active"),
            (self.thread, "queuedMessageCount", False),
            (self.thread, "queuedMessageCount", 1), (self.thread, "activeBackgroundAgentCount", 1),
        ]:
            old = target[key]
            target[key] = bad
            with self.subTest(key=key), self.assertRaises(Refused):
                self.invoke("archive")
            target[key] = old
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
