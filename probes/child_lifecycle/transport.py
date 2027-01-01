#!/usr/bin/env python3
"""BB probe for ChildLifecycle. Only the owner writes ALULA_CHILD_TICKETS.

<ticket>.json binds ticket, projectId, parentThreadId, threadId, environmentId,
hostId, path, scratchRoot, policy (review/work), report (sibling filename),
sha256 (lowercase report digest), accepted and merged (true for work).
ALULA_SELECTEL_HOST_ID binds BB to the operator's selectel SSH destination.
Keep this directory private, persistent and outside the child's scratch.
Preserve incomplete markers for reconciliation after ambiguous commands.
"""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass


class Refused(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Refused(message)


def bb(action, child):
    require(action in ("get", "archive", "stop", "list"), "unsupported operation")
    require(re.fullmatch("thr_[a-zA-Z0-9]+", child), "invalid thread")
    cli = shutil.which("bb")
    require(cli, "bb unavailable")
    args = (["--parent-thread", child, "--include-hidden", "--limit", "1"]
            if action == "list" else [child])
    result = subprocess.run([cli, "thread", action, *args, "--json"],
                            capture_output=True, timeout=60, check=True)
    return json.loads(result.stdout, object_pairs_hook=unique)


@dataclass(frozen=True)
class Binding:
    project: str
    parent: str
    child: str
    environment: str
    host: str
    path: str

    def observe(self, run=bb):
        response = run("get", self.child)
        t, e = response["thread"], response["environment"]
        require(self.parent != self.child and t["id"] == self.child and
                t["parentThreadId"] == self.parent and
                t["projectId"] == self.project == e["projectId"] and
                t["environmentId"] == self.environment == e["id"] and
                e["hostId"] == self.host and e["path"] == self.path,
                "ownership mismatch")
        require(e["environmentProviderInstanceKey"] == self.child and
                e["managed"] is False and e["isGitRepo"] is False and
                e["isWorktree"] is False and e["additionalPaths"] == [] and
                e["workspaceProvisionType"] == "unmanaged" and
                t["workEnvironmentIds"] == [] and t["deletedAt"] is None,
                "not a dedicated scratch environment")
        archived = t["archivedAt"]
        require(archived is None or type(archived) is int and archived > 0,
                "invalid archive timestamp")
        quiet = (t["status"] == t["runtime"]["displayStatus"] == "idle" and
                 t["runtime"]["failure"] is None and t["failedTurn"] is None and
                 all(type(t[k]) is int and t[k] == 0 for k in
                     ("queuedMessageCount", "activeBackgroundAgentCount")))
        return {"threadId": self.child, "parentThreadId": self.parent,
                "quiet": quiet, "archivedAt": archived}

    def archive_once(self, run=bb):
        """One authorized attempt. Recovery must use observe, never retry."""
        before = self.observe(run)
        require(before["quiet"], "child not quiescent")
        require(before["archivedAt"] is None, "archive without owner receipt")
        require(run("list", self.child) == [], "refuse cascading archive")
        receipt = run("archive", self.child)
        after = self.observe(run)
        require(after["quiet"] and after["archivedAt"] is not None,
                "outcome unknown")
        require(receipt["ok"] is True and receipt["threadId"] == self.child
                and receipt["alreadyArchived"] is False
                and type(receipt["archivedAt"]) is int
                and receipt["archivedAt"] == after["archivedAt"] and
                receipt["archivedThreadIds"] == [self.child],
                "archive receipt mismatch")
        return after


def absent(path):
    # Only ENOENT on the final component is positive evidence. A missing
    # mount, unavailable host or inaccessible parent is not a clean result.
    code = """import os,sys
p=sys.stdin.read()
root=os.path.dirname(p)
if os.path.realpath(root)!=root: sys.exit(1)
fd=os.open(root,os.O_DIRECTORY|os.O_NOFOLLOW)
try: os.stat(os.path.basename(p), dir_fd=fd, follow_symlinks=False)
except FileNotFoundError: print('absent',end='')
else: sys.exit(1)
"""
    import shlex
    result = subprocess.run(["ssh", "-oBatchMode=yes", "selectel",
                             "python3 -c " + shlex.quote(code)],
                            input=path.encode(), capture_output=True,
                            timeout=45, check=True)
    return result.stdout == b"absent"


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate key")
    return result


def dispatch(operation, ticket, root, host, run=bb, missing=absent):
    require(operation in ("archive", "stop", "verify"), "unexpected command")
    require(re.fullmatch("[a-zA-Z0-9_-]{1,100}", ticket), "invalid ticket")
    require(root.is_absolute(), "missing ticket directory")
    root = root.resolve(strict=True)
    record = root / (ticket + ".json")
    require(not record.is_symlink(), "linked ticket")
    raw = record.read_bytes()
    data = json.loads(raw, object_pairs_hook=unique)
    require(data["ticket"] == ticket and host and data["hostId"] == host, "wrong target")
    require(data["policy"] == "review" or
            (data["policy"] == "work" and data["accepted"] is True and
             data["merged"] is True), "work not accepted and merged")
    path = PurePosixPath(data["path"])
    require(path.anchor == "/" and ".." not in path.parts and str(path) == data["path"]
            and str(path.parent) == data["scratchRoot"] and path.parent != PurePosixPath("/"),
            "not a direct child of the scratch root")
    binding = Binding(data["projectId"], data["parentThreadId"], data["threadId"],
                      data["environmentId"], host, str(path))
    require(re.fullmatch("[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", data["report"]), "invalid report")
    report = root / data["report"]

    def evidence():
        require(report != record and not report.is_symlink() and report.is_file()
                and report.stat().st_size > 0 and record.read_bytes() == raw and
                hashlib.sha256(report.read_bytes()).hexdigest() == data["sha256"],
                "report or ticket changed")

    evidence()
    before = binding.observe(run)
    require(before["quiet"], "child busy")
    stamp = hashlib.sha256(raw).hexdigest()
    marker = root / f".{ticket}.{operation}"
    if operation != "archive":
        previous = "archive" if operation == "stop" else "stop"
        prior = root / f".{ticket}.{previous}"
        require(before["archivedAt"] is not None and prior.is_file() and
                not prior.is_symlink() and prior.read_text() ==
                f"{stamp}:{before['archivedAt']}", "missing confirmed predecessor")
    if operation == "verify":
        require(missing(str(path)), "scratch remains")
        require(binding.observe(run) == before, "receiver changed")
        require(missing(str(path)), "scratch returned")
        evidence()
    elif marker.exists():
        require(not marker.is_symlink() and before["archivedAt"] is not None and
                marker.read_text() == f"{stamp}:{before['archivedAt']}", "unknown outcome")
    else:
        # Exclusive reservation precedes the side effect, even on a lost reply.
        with marker.open("x", encoding="ascii") as output:
            os.fsync(output.fileno())
            if operation == "archive":
                after = binding.archive_once(run)
            else:
                receipt = run("stop", binding.child)
                require(receipt["ok"] is True and receipt["threadId"] == binding.child
                        and receipt["progress"] == "complete" and receipt["status"] == "idle",
                        "stop not confirmed")
                after = binding.observe(run)
                require(after == before, "receiver changed")
            evidence()
            output.write(f"{stamp}:{after['archivedAt']}")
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
