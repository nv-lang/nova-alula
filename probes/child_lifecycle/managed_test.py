# SPDX-License-Identifier: MIT OR Apache-2.0
"""Isolated managed transport acceptance. No BB, SSH or real cleanup."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import managed
import work_fixture


class ManagedTransport(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve(strict=True)
        self.data = dict(ticket="t", projectId="p", parentThreadId="thr_p",
                         threadId="thr_c", environmentId="e", hostId="h",
                         worktreeRoot="/copies", path="/copies/thr_c-1/nova",
                         scratchRoot="/storage/thr_c", scratch="/storage/thr_c/scratchpad",
                         branch="bb/plan-thr_c", head="b" * 40,
                         policy="work", accepted=True, merged=True, report="proof",
                         sha256=hashlib.sha256(b"result").hexdigest())
        (self.root / "proof").write_bytes(b"result")
        self.thread = dict(id="thr_c", projectId="p", parentThreadId="thr_p",
                           deletedAt=None, workEnvironmentIds=[], environmentId="e",
                           runtime=dict(displayStatus="idle", failure=None), status="idle",
                           failedTurn=None, queuedMessageCount=0,
                           activeBackgroundAgentCount=0, archivedAt=None)
        self.env = dict(id="e", projectId="p", hostId="h", path=self.data["path"],
                        managed=True, isGitRepo=True, isWorktree=True, additionalPaths=[],
                        branchName=self.data["branch"], environmentProviderId="git-worktree",
                        environmentProviderInstanceKey="thr_c-1", heldBy=None, status="ready",
                        workspaceProvisionType="managed-worktree",
                        lifecycle=dict(phase="active", teardown=None))
        self.git = work_fixture.prepare(self.root, self.data)
        self.current = ["refs/heads/" + self.data["branch"], self.data["head"]]
        self.effects, self.probes, self.children = [], [], []
        self.elapsed, self.after, self.lost = 0, 3, ""
        self.returning = None

    def retire(self):
        self.env.update(path=None, status="destroyed",
                        lifecycle=dict(phase="destroyed",
                                       teardown=dict(status="removed", needsRecovery=False)))

    def tick(self, dt):
        self.elapsed += dt
        if self.elapsed >= self.after:
            self.retire()

    def command(self, op, child):
        self.assertEqual(child, "thr_c")
        if op == "get":
            return deepcopy(dict(thread=self.thread, environment=self.env))
        if op == "list":
            return self.children
        self.effects.append(op)
        if op == "archive":
            self.thread["archivedAt"] = 123
            self.env["lifecycle"]["phase"] = "retiring"
            receipt = dict(ok=True, threadId=child, alreadyArchived=False,
                           archivedAt=123, archivedThreadIds=[child])
        else:
            self.assertEqual(op, "stop")
            receipt = dict(ok=True, threadId=child, status="idle", progress="complete")
        if op == self.lost:
            raise TimeoutError(op)
        return receipt

    def missing(self, path):
        self.probes.append(path)
        # Reappearance after the intervening BB observation.
        return (path, self.probes.count(path)) != self.returning

    def invoke(self, op):
        (self.root / "t.json").write_text(json.dumps(self.data), encoding="ascii")
        return managed.dispatch(op, "t", self.root, "h", self.command,
                                lambda path: self.current, self.missing,
                                lambda: self.elapsed, self.tick)

    def test_turn_during_final_checkout(self):
        class Checkout(list):
            def __eq__(self, value):
                if self.checked:
                    thread["queuedMessageCount"] = 1
                self.checked = True
                return super().__eq__(value)
        thread = self.thread
        self.current = Checkout(self.current)
        self.current.checked = False
        with self.assertRaises(managed.Refused):
            self.invoke("archive")
        self.assertEqual(thread["queuedMessageCount"], 1)
        self.assertEqual(self.effects, [])

    def test_release_moves_during_child_listing(self):
        original = self.command
        def move(op, child):
            if op == "list":
                self.git("commit", "--allow-empty", "-qm", "later")
            return original(op, child)
        self.command = move
        with self.assertRaises(managed.Refused):
            self.invoke("archive")
        self.assertEqual(self.effects, [])

    def test_head_changes_during_child_listing(self):
        original = self.command

        def drift(op, child):
            result = original(op, child)
            if op == "list":
                self.current[1] = "0" * 40
            return result

        self.command = drift
        with self.assertRaises(managed.Refused):
            self.invoke("archive")
        self.assertEqual(self.effects, [])

    def stopped(self):
        self.assertEqual(self.invoke("archive"), "archive:t")
        self.assertEqual(self.invoke("stop"), "stop:t")

    def test_retiring_is_transient_and_receipts_replay_without_repeating_effects(self):
        self.after = 300
        self.stopped()
        with self.assertRaises(managed.Refused):
            self.invoke("verify")
        self.assertEqual(self.probes, [])
        self.assertEqual(self.invoke("clean"), "clean:t")
        self.assertEqual(self.elapsed, 300)
        self.assertEqual(self.invoke("verify"), "verify:t")
        self.assertEqual(self.probes, ["/copies/thr_c-1", self.data["scratch"]] * 4)
        for operation in ("archive", "stop", "clean", "verify"):
            self.assertEqual(self.invoke(operation), operation + ":t")
        self.assertEqual(self.effects, ["archive", "stop"])

    def removing(self):
        # Both captured Selectel handovers reported error during removal.
        self.env.update(path=self.data["path"], status="error", lifecycle=dict(
            phase="teardown", teardown=dict(status="running", needsRecovery=False)))

    def test_running_teardown_is_only_an_observation_during_clean(self):
        self.stopped()
        self.removing()
        for op in ("archive", "stop", "verify"):
            with self.subTest(operation=op), self.assertRaises(managed.Refused):
                self.invoke(op)
        self.assertEqual(self.elapsed, 0)
        self.assertEqual(self.probes, [])
        self.after = 9
        self.assertEqual(self.invoke("clean"), "clean:t")
        self.assertEqual(self.elapsed, 9)
        self.assertEqual(self.invoke("verify"), "verify:t")
        self.assertEqual(self.effects, ["archive", "stop"])
        self.assertEqual(self.probes, ["/copies/thr_c-1", self.data["scratch"]] * 4)

    def test_retiring_then_running_then_removed(self):
        self.stopped()
        tick = self.tick

        def transition(dt):
            tick(dt)
            if self.elapsed == 303:
                self.removing()

        self.after, self.tick = 306, transition
        self.assertEqual(self.invoke("clean"), "clean:t")
        self.assertEqual(self.elapsed, 306)
        self.assertEqual(self.invoke("verify"), "verify:t")
        self.assertEqual(self.effects, ["archive", "stop"])

    def test_running_cannot_hide_a_changed_owner_or_archive(self):
        self.stopped()
        self.removing()
        for obj, key, bad in [
            (self.thread, "archivedAt", 456), (self.thread, "parentThreadId", "thr_x"),
            (self.env, "environmentProviderInstanceKey", "thr_c-2"),
            (self.env, "branchName", "new"), (self.env, "path", "/foreign"),
        ]:
            def drift(dt):
                self.elapsed += dt
                obj[key] = bad

            original = obj[key]
            self.elapsed, self.tick = 0, drift
            with self.subTest(field=key), self.assertRaises(managed.Refused):
                self.invoke("clean")
            self.assertEqual(self.elapsed, 3)
            self.assertFalse((self.root / ".t.clean").exists())
            obj[key] = original
        self.assertEqual(self.effects, ["archive", "stop"])
        self.assertEqual(self.probes, [])

    def test_other_provider_errors_require_reconciliation(self):
        self.stopped()
        self.removing()
        life = self.env["lifecycle"]
        teardown = life["teardown"]
        for obj, key, bad in [
            (self.thread, "archivedAt", None), (self.thread, "archivedAt", 456),
            (self.env, "path", None), (self.env, "status", "ready"),
            (life, "phase", "unknown"), (life, "teardown", None),
            (teardown, "needsRecovery", True), (teardown, "needsRecovery", None),
            (teardown, "needsRecovery", 0), (teardown, "status", "failed"),
            (teardown, "status", "removed"), (teardown, "status", "waiting"),
        ]:
            original, obj[key] = obj[key], bad
            with self.subTest(field=key, bad=bad), self.assertRaises(managed.Refused):
                self.invoke("clean")
            obj[key] = original
        self.assertEqual(self.elapsed, 0)
        self.assertEqual(self.effects, ["archive", "stop"])
        self.assertFalse((self.root / ".t.clean").exists())

    def test_running_never_restarts_the_retirement_deadline(self):
        self.stopped()

        def hang(dt):
            self.elapsed += dt
            if self.elapsed >= 303:
                self.removing()

        self.tick = hang
        with self.assertRaisesRegex(managed.Refused, "timed out"):
            self.invoke("clean")
        self.assertEqual(self.elapsed, 480)
        self.assertEqual(self.effects, ["archive", "stop"])
        self.assertFalse((self.root / ".t.clean").exists())

    def test_late_provider_answer_does_not_confirm_cleanup(self):
        self.stopped()
        self.removing()
        original = self.command

        def slow(op, child):
            result = original(op, child)
            if self.elapsed:
                self.elapsed += 480
            return result

        self.command = slow
        with self.assertRaisesRegex(managed.Refused, "timed out"):
            self.invoke("clean")
        self.assertEqual(self.effects, ["archive", "stop"])
        self.assertEqual(self.probes, [])
        self.assertFalse((self.root / ".t.clean").exists())

    def test_a_reappearing_path_after_running_prevents_a_receipt(self):
        self.stopped()
        self.removing()
        tick = self.tick
        for path in ("/copies/thr_c-1", self.data["scratch"]):
            self.removing()
            self.elapsed, self.tick = 0, tick
            self.probes.clear()
            self.returning = path, 2
            with self.subTest(path=path), self.assertRaises(managed.Refused):
                self.invoke("clean")
            self.assertEqual(self.elapsed, 3)
            self.assertFalse((self.root / ".t.clean").exists())
        self.assertEqual(self.effects, ["archive", "stop"])

    def test_retiring_cannot_return_to_active(self):
        self.stopped()
        def reverse(dt):
            self.elapsed += dt
            if self.elapsed == 3:
                self.env["lifecycle"]["phase"] = "active"
            else:
                self.retire()
        self.tick = reverse
        with self.assertRaisesRegex(managed.Refused, "reversed"):
            self.invoke("clean")
        self.assertFalse((self.root / ".t.clean").exists())
        self.assertEqual(self.effects, ["archive", "stop"])

    def test_running_then_retiring_is_not_a_completed_teardown(self):
        self.stopped()
        self.removing()

        def reversal(dt):
            self.elapsed += dt
            if self.elapsed == 3:
                self.env.update(status="ready", lifecycle=dict(phase="retiring", teardown=None))
            else:
                self.retire()

        self.tick = reversal
        with self.assertRaises(managed.Refused):
            self.invoke("clean")
        self.assertEqual(self.elapsed, 3)
        self.assertEqual(self.effects, ["archive", "stop"])
        self.assertFalse((self.root / ".t.clean").exists())

    def test_recovery_requested_during_removal_prevents_receipt(self):
        self.stopped()
        self.removing()

        def changed(dt):
            self.elapsed += dt
            if self.elapsed == 3:
                self.env["lifecycle"]["teardown"]["needsRecovery"] = True
            else:
                self.retire()

        self.tick = changed
        with self.assertRaises(managed.Refused):
            self.invoke("clean")
        self.assertEqual(self.elapsed, 3)
        self.assertEqual(self.effects, ["archive", "stop"])
        self.assertFalse((self.root / ".t.clean").exists())

    def test_still_retiring_cannot_issue_clean_and_retry_only_observes(self):
        self.stopped()
        self.after = 9999
        with self.assertRaises(managed.Refused):
            self.invoke("clean")
        self.assertLess(self.elapsed, 900)
        self.assertFalse((self.root / ".t.clean").exists())
        self.retire()
        self.assertEqual(self.invoke("clean"), "clean:t")
        self.assertEqual(self.invoke("verify"), "verify:t")
        self.assertEqual(self.effects, ["archive", "stop"])

    def test_a_returning_path_invalidates_even_a_previous_clean_receipt(self):
        self.stopped()
        self.invoke("clean")
        for path in ("/copies/thr_c-1", self.data["scratch"]):
            for at in (1, 2):
                self.probes.clear()
                self.returning = path, at
                with self.subTest(path=path, observation=at), self.assertRaises(managed.Refused):
                    self.invoke("verify")
        self.assertEqual(self.effects, ["archive", "stop"])

    def test_provider_can_finish_before_stop(self):
        self.invoke("archive")
        self.retire()
        for op in ("stop", "clean", "verify"):
            self.invoke(op)
        self.assertEqual(self.effects, ["archive", "stop"])

    def test_destroyed_without_confirmation_does_not_count(self):
        self.stopped()
        self.retire()
        for obj, key, bad in [
            (self.env, "path", "/other/checkout"),
            (self.env, "branchName", "bb/a"),
            (self.env, "status", "ready"),
            (self.env["lifecycle"]["teardown"], "status", "failed"),
            (self.env["lifecycle"]["teardown"], "needsRecovery", True),
            (self.thread, "archivedAt", 456),
        ]:
            original, obj[key] = obj[key], bad
            with self.subTest(key=key), self.assertRaises(managed.Refused):
                self.invoke("clean")
            obj[key] = original

    def test_swapped_report_or_ticket_after_stop(self):
        self.stopped()
        self.retire()
        self.data["head"] = "a" * 40
        with self.assertRaises(managed.Refused):
            self.invoke("clean")
        self.data["head"] = self.current[1]
        (self.root / "proof").write_bytes(b"other")
        with self.assertRaises(managed.Refused):
            self.invoke("clean")

    def test_changes_before_archive_are_not_silently_discarded(self):
        for obj, key, bad in [
            (self.thread, "status", "active"), (self.thread, "activeBackgroundAgentCount", 1),
            (self.thread, "failedTurn", "failed"), (self.thread, "queuedMessageCount", 1),
            (self.thread, "parentThreadId", "thr_other"), (self.thread, "environmentId", "env_x"),
            (self.thread, "workEnvironmentIds", ["another"]),
            (self.env, "branchName", "another"), (self.env, "path", "/foreign/nova"),
            (self.env, "environmentProviderInstanceKey", "thr_c-2"),
            (self.env, "managed", False), (self.env, "hostId", "elsewhere"),
            (self.env, "heldBy", "user"), (self.env, "isWorktree", False),
            (self.env, "additionalPaths", ["/other"]), (self.data, "accepted", False),
            (self.data, "merged", False), (self.data, "report", "../other"),
            (self.data, "worktreeRoot", "/copies/.."), (self.data, "scratch", self.data["path"]),
            (self.data, "head", "abc"), (self.current, 0, "refs/heads/another"),
            (self.current, 1, "a" * 40),
        ]:
            original, obj[key] = obj[key], bad
            with self.subTest(key=key), self.assertRaises(managed.Refused):
                self.invoke("archive")
            obj[key] = original
        self.children.append({"id": "thr_another"})
        with self.assertRaises(managed.Refused):
            self.invoke("archive")
        self.assertEqual(self.effects, [])

    def test_lost_archive_cannot_trigger_another_attempt_or_stop(self):
        self.lost = "archive"
        with self.assertRaises(TimeoutError):
            self.invoke("archive")
        for op in ("archive", "stop", "clean", "verify"):
            with self.assertRaises(managed.Refused):
                self.invoke(op)
        self.assertEqual(self.effects, ["archive"])

    def test_lost_stop_blocks_clean_without_repeating_stop(self):
        self.invoke("archive")
        self.lost = "stop"
        with self.assertRaises(TimeoutError):
            self.invoke("stop")
        self.retire()
        for op in ("stop", "clean", "verify"):
            with self.assertRaises(managed.Refused):
                self.invoke(op)
        self.assertEqual(self.effects, ["archive", "stop"])


if __name__ == "__main__":
    unittest.main()
