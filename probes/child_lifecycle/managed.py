#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""ChildLifecycle transport for BB-managed Selectel Git worktrees.

Use the same owner directory and report fields as transport.py. In addition
pin branch, head (full Git SHA), worktreeRoot (the provider's worktrees
directory) and scratch (the direct, private child of scratchRoot). Reserve
the worktree and scratch as distinct paths. The owner checks and removes
scratch after saving the results. Only BB retires the managed worktree.
Use a 900000 ms Process timeout to allow for provider retirement.

The owner handles spawn and wait. This driver handles archive, stop, clean
and verify. An incomplete effect marker needs reconciliation by the owner.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from transport import Binding, Refused, absent, bb, require, unique, work_evidence


# No path or ref is interpolated into a shell command. The only remote
# commands allowed here are observations on the host pinned by the owner.
GIT_PROBE = r"""
import json, os, subprocess, sys
p = json.load(sys.stdin)
def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", "--no-replace-objects",
                                    "-c", "core.fsmonitor=false", "-C", p, *args])
if (not os.path.isabs(p) or os.path.realpath(p) != p
        or git("rev-parse", "--show-toplevel").decode().rstrip("\n") != p
        or git("status", "--porcelain=v1", "--ignored", "--ignore-submodules=none", "--untracked-files=all", "-z")):
    sys.exit(1)
print(json.dumps([git("symbolic-ref", "--quiet", "HEAD").decode().rstrip("\n"),
                  git("rev-parse", "--verify", "HEAD").decode().rstrip("\n")]))
"""


def checkout(path):
    result = subprocess.run(
        ["ssh", "-oBatchMode=yes", "selectel", "python3 -IB -c " + shlex.quote(GIT_PROBE)],
        input=json.dumps(path).encode(), check=True, capture_output=True, timeout=45)
    return json.loads(result.stdout)


def absolute(value):
    p = PurePosixPath(value)
    require(p.anchor == "/" and p.parent != p and ".." not in p.parts
            and str(p) == value and all(c.isprintable() for c in value), "bad path")
    return p


@dataclass(frozen=True)
class Managed(Binding):
    branch: str
    head: str
    scratch: str

    @classmethod
    def from_record(cls, data):
        child = data["threadId"]
        path, scratch = absolute(data["path"]), absolute(data["scratch"])
        require(path.parent.parent == absolute(data["worktreeRoot"]) and
                re.fullmatch(re.escape(child) + r"-[1-9][0-9]*", path.parent.name),
                "worktree outside its assigned provider instance")
        require(scratch.parent == absolute(data["scratchRoot"]) and
                path.parent not in (scratch, *scratch.parents) and
                scratch not in path.parents, "scratch is not independent")
        require(re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", data["head"])
                and data["branch"] and not data["branch"].startswith("refs/"),
                "missing branch or commit")
        return cls(data["projectId"], data["parentThreadId"], child,
                   data["environmentId"], data["hostId"], str(path),
                   data["branch"], data["head"], str(scratch))

    @property
    def instance(self):
        return PurePosixPath(self.path).parent

    def observe(self, run=bb, *, cleaning=False):
        snapshot = run("get", self.child)
        t, e = snapshot["thread"], snapshot["environment"]
        require(self.parent != self.child and t["id"] == self.child and
                t["parentThreadId"] == self.parent and
                t["projectId"] == self.project == e["projectId"] and
                t["environmentId"] == self.environment == e["id"] and
                e["hostId"] == self.host and e["branchName"] == self.branch and
                e["environmentProviderInstanceKey"] == self.instance.name,
                "ownership mismatch")
        require(e["environmentProviderId"] == "git-worktree" and
                e["workspaceProvisionType"] == "managed-worktree" and
                e["managed"] is True and e["isGitRepo"] is True and
                e["isWorktree"] is True and e["additionalPaths"] == [] and
                e["heldBy"] is None and t["workEnvironmentIds"] == [] and
                t["deletedAt"] is None, "not a dedicated managed worktree")
        archived = t["archivedAt"]
        require(archived is None or type(archived) is int and archived > 0,
                "invalid archive timestamp")
        require(t["status"] == t["runtime"]["displayStatus"] == "idle"
                and t["runtime"]["failure"] is None and t["failedTurn"] is None
                and all(type(t[k]) is int and t[k] == 0 for k in
                        ("queuedMessageCount", "activeBackgroundAgentCount")),
                "child has pending or failed work")
        life = e["lifecycle"]
        phase = life["phase"]
        if phase == "destroyed":
            # BB clears path when teardown completes. The owner's path
            # remains pinned by the pre-archive receipt and ticket digest.
            require(archived is not None and e["status"] == "destroyed" and
                    e["path"] in (None, self.path) and
                    life["teardown"]["status"] == "removed" and
                    life["teardown"]["needsRecovery"] is False,
                    "teardown not confirmed")
        elif cleaning and phase == "teardown":
            # During removal BB can briefly report "error". Only clean
            # with matching archive and stop receipts may wait it out.
            removal = life["teardown"]
            require(archived is not None and e["path"] == self.path and
                    e["status"] == "error" and isinstance(removal, dict) and
                    removal.get("status") == "running" and
                    removal.get("needsRecovery") is False,
                    "provider state not confirmed")
        else:
            require(e["path"] == self.path and e["status"] == "ready" and
                    phase in ("active", "retiring") and life["teardown"] is None,
                    "provider state not confirmed")
            require(archived is not None or phase == "active", "premature retirement")
        return {"archivedAt": archived, "quiet": True, "phase": phase}

    def gone(self, run, missing, archived):
        def check_paths():
            # The provider drops the entire instance directory. Its
            # worktrees parent must still be observable.
            require(missing(str(self.instance)), "worktree instance remains")
            require(missing(self.scratch), "private scratch remains")
        check_paths()
        observed = self.observe(run)
        require(observed["archivedAt"] == archived and observed["phase"] == "destroyed",
                "worktree not retired")
        check_paths()


def dispatch(operation, ticket, root, host, run=bb, inspect=checkout, missing=absent,
             now=time.monotonic, pause=time.sleep):
    require(operation in ("archive", "stop", "clean", "verify"), "unexpected command")
    require(re.fullmatch("[a-zA-Z0-9_-]{1,100}", ticket), "invalid ticket")
    require(root.is_absolute(), "missing ticket directory")
    root = root.resolve(strict=True)
    record = root / (ticket + ".json")
    require(record.is_file() and not record.is_symlink(), "invalid ticket file")
    raw = record.read_bytes()
    data = json.loads(raw, object_pairs_hook=unique)
    require(data["ticket"] == ticket and host and data["hostId"] == host, "wrong target")
    require(data["policy"] == "review" or
            (data["policy"] == "work" and data["accepted"] is True and
             data["merged"] is True), "work not accepted and merged")
    binding = Managed.from_record(data)
    require(re.fullmatch("[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", data["report"]), "invalid report")
    report = root / data["report"]
    stamp = hashlib.sha256(raw).hexdigest()

    def evidence():
        work_evidence(data, root, managed=True)
        require(report != record and not report.is_symlink() and report.is_file()
                and report.stat().st_size > 0 and not record.is_symlink()
                and record.read_bytes() == raw and
                hashlib.sha256(report.read_bytes()).hexdigest() == data["sha256"],
                "ticket or report changed")

    def mark(op):
        return root / f".{ticket}.{op}"

    evidence()
    cleaning = operation == "clean"
    deadline = now() + 480 if cleaning else None
    before = binding.observe(run, cleaning=cleaning)
    archived = before["archivedAt"]
    receipt = f"{stamp}:{archived}"
    order = ("archive", "stop", "clean", "verify")
    for previous in order[:order.index(operation)]:
        path = mark(previous)
        require(archived is not None and not path.is_symlink() and path.is_file()
                and path.read_text("ascii") == receipt, "unconfirmed predecessor")

    marker = mark(operation)
    if operation in ("clean", "verify"):
        # Clean is an observation of BB-owned cleanup, never a second
        # archive or a filesystem delete. A retry can only poll again.
        if cleaning:
            timeout = "timed out waiting for the provider"
            phases = ("active", "retiring", "teardown", "destroyed")
            while before["phase"] != "destroyed":
                remaining = deadline - now()
                require(remaining > 0, timeout)
                pause(min(3, remaining))
                require(now() < deadline, timeout)
                previous = before["phase"]
                before = binding.observe(run, cleaning=True)
                require(before["archivedAt"] == archived, "archive identity changed")
                require(phases.index(before["phase"]) >= phases.index(previous),
                        "provider teardown reversed")
            require(now() < deadline, timeout)
        require(before["phase"] == "destroyed", "provider cleanup still pending")
        binding.gone(run, missing, archived)
        evidence()
        if cleaning:
            require(now() < deadline, timeout)
        if cleaning and not marker.exists():
            with marker.open("x", encoding="ascii") as output:
                output.write(receipt)
                output.flush()
                os.fsync(output.fileno())
        if cleaning:
            require(not marker.is_symlink() and marker.read_text("ascii") == receipt,
                    "clean receipt changed")
    elif marker.exists():
        require(archived is not None and not marker.is_symlink()
                and marker.read_text("ascii") == receipt, "unknown outcome")
    else:
        def verify_checkout():
            require(archived is None and
                    inspect(binding.path) == ["refs/heads/" + binding.branch, binding.head],
                    "wrong branch or revision")
            evidence()

        def checked_run(action, child):
            # BB reads during archive_once may span a checkout change.
            if action == "archive":
                verify_checkout()
                require(binding.observe(run)["archivedAt"] is None, "archive state changed")
            return run(action, child)

        if operation == "archive":
            verify_checkout()
        evidence()
        # Persist an exclusive intent before changing BB. Lost replies
        # leave an empty marker for reconciliation, never a second attempt.
        with marker.open("x", encoding="ascii") as output:
            os.fsync(output.fileno())
            if operation == "archive":
                archived = binding.archive_once(checked_run)["archivedAt"]
            else:
                result = run("stop", binding.child)
                require(result["ok"] is True and result["threadId"] == binding.child
                        and result["progress"] == "complete" and result["status"] == "idle",
                        "stop not confirmed")
                require(binding.observe(run)["archivedAt"] == archived, "archive changed")
            evidence()
            output.write(f"{stamp}:{archived}")
            output.flush()
            os.fsync(output.fileno())
    return f"{operation}:{ticket}"


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 3 and not sys.stdin.buffer.read(1), "invalid request")
        result = dispatch(*sys.argv[1:], Path(os.environ["ALULA_CHILD_TICKETS"]),
                          os.environ["ALULA_SELECTEL_HOST_ID"])
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        sys.exit(1)
    sys.stdout.buffer.write(result.encode("ascii"))
