#!/usr/bin/python3 -I
"""Run the pinned Oracle chain with a persistent, in-process transport double."""

import base64
import contextlib
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
import urllib.request

SOURCE = "48dd80f2982cf3f9525047acc00d79f6382c1331"
REPO = "nv-lang/nova"
TAG = "oracle-v0.1.19"
BASE = "/repos/" + REPO
TAG_OBJECT = "a" * 40
REVIEW_PATH = "docs/dev/github-pages-oracle-v0.1.19.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(root, *args):
    return subprocess.check_output(["git", "-C", root, *args])


def load(root):
    path = root / "scripts/release/oracle_release.py"
    head, *parents = git(root, "rev-list", "--parents", "-n1", "HEAD").decode().split()
    if head != SOURCE:
        changed = git(root, "diff", "--name-only", SOURCE, head).decode().splitlines()
        review = json.loads(git(root, "show", f"{head}:{REVIEW_PATH}"))
        if (parents != [SOURCE] or changed != [REVIEW_PATH]
                or review["reviewed_by"] != "Synthetic Selectel orchestration fixture"
                or not review["decision"].startswith("Fixture only;")):
            raise ValueError("expected the pinned revision or its synthetic review-only child")
    for relative in (
        "scripts/release/oracle_release.py",
        "scripts/guards/check-release-platforms.py",
        "scripts/guards/check-release-note-links.py",
    ):
        if (root / relative).read_bytes() != git(root, "show", f"{SOURCE}:{relative}"):
            raise ValueError(f"fixture code differs from {SOURCE}: {relative}")
    spec = importlib.util.spec_from_file_location("oracle_chain", path)
    chain = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(chain)
    return chain


def save(path, state):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        json.dump(state, file, sort_keys=True)
        file.flush()
        os.fsync(file.fileno())
    os.replace(file.name, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Double:
    def __init__(self, path, read_only):
        self.path = path
        self.state = json.loads(path.read_text())
        self.read_only = read_only
        self.draft_reads = 0

    def request(self, request, timeout=None):
        url = urlsplit(request.full_url)
        method = request.get_method()
        print(f"local {method} {url.path}" + (f"?{url.query}" if url.query else ""))
        if url.scheme != "https" or not url.path.startswith(BASE):
            raise AssertionError(f"unexpected local request: {request.full_url}")
        if self.read_only and method != "GET":
            raise AssertionError("write during read-only reconciliation")
        part = url.path.removeprefix(BASE)
        query = parse_qs(url.query)
        state = self.state
        releases = state["releases"]
        if url.netloc == "api.github.com" and method == "GET":
            if part == "":
                return self.reply({"description": state["about"]})
            if part == "/git/ref/tags/" + TAG:
                return self.reply({"object": {"type": "tag", "sha": TAG_OBJECT}})
            if part == "/git/tags/" + TAG_OBJECT:
                return self.reply({"object": {"type": "commit", "sha": state["target"]}})
            run = re.fullmatch(r"/actions/workflows/([^/]+)/runs", part)
            if run:
                entries = state["runs"][run[1]]
                return self.reply({"workflow_runs": [
                    item for item in entries if [item["head_sha"]] == query.get("head_sha")
                    and [item["event"]] == query.get("event")
                ]})
            if part == "/releases":
                return self.reply([self.public(item) for item in releases])
            if part == "/releases/tags/" + TAG:
                for item in releases:
                    if item["tag_name"] == TAG and not item["draft"]:
                        return self.reply(self.public(item))
                self.missing(request)
            for item in releases:
                if part == f"/releases/{item['id']}":
                    self.draft_reads += 1
                    if state.get("change_on_read") and self.draft_reads > 1:
                        item = {**item, "body": item["body"] + "\nfixture changed"}
                    return self.reply(self.public(item))
                for asset in item["assets"]:
                    if part == f"/releases/assets/{asset['id']}":
                        if state.get("fail_read"):
                            raise URLError("injected local asset read failure")
                        return io.BytesIO(base64.b64decode(asset["bytes"]))
        if url.netloc == "api.github.com" and method == "POST" and part == "/releases":
            body = json.loads(request.data)
            assert body["draft"] is True and body["prerelease"] is True and body["tag_name"] == TAG
            assert not releases
            item = dict(body, id=101, assets=[],
                        upload_url=f"https://uploads.github.com{BASE}/releases/101/assets{{?name,label}}")
            releases.append(item)
            self.written("create")
            return self.reply(self.public(item))
        if (url.netloc == "uploads.github.com" and method == "POST"
                and part == "/releases/101/assets"):
            name, = query["name"]
            item, = releases
            assert name not in {asset["name"] for asset in item["assets"]}
            asset_id = 102 + len(item["assets"])
            asset = dict(id=asset_id, name=name, size=len(request.data), state="uploaded",
                         digest="sha256:" + digest(request.data),
                         url=f"https://api.github.com{BASE}/releases/assets/{asset_id}")
            item["assets"].append(dict(asset, bytes=base64.b64encode(request.data).decode()))
            self.written("upload:" + name)
            return self.reply(asset)
        raise AssertionError(f"unexpected local request: {method} {request.full_url}")

    def written(self, effect):
        self.state["writes"].append(effect)
        save(self.path, self.state)
        if self.state.get("lose") == effect:
            raise URLError("local double committed the write and lost the response")

    @staticmethod
    def missing(request):
        raise HTTPError(request.full_url, 404, "Not Found", {}, io.BytesIO(b""))

    @staticmethod
    def reply(body):
        return io.BytesIO(json.dumps(body).encode())

    @staticmethod
    def public(item):
        return {**item, "assets": [{k: v for k, v in asset.items() if k != "bytes"}
                                   for asset in item["assets"]]}


def cli(chain, *args):
    with contextlib.ExitStack() as stack:
        previous = sys.argv
        stack.callback(setattr, sys, "argv", previous)
        sys.argv = ["oracle_release.py", *map(str, args)]
        return chain.main()


def verify(chain, root, source, paths, known_id):
    chain.REPO = REPO
    chain.verify_source(REPO, TAG, source, root)
    title, notes = chain.notes_for(TAG, source, root, REPO)
    review = chain.check_pages(root, TAG, source)
    chain.check_live_pages(REPO, review, False)
    listed = unique_draft(chain, known_id)
    path = f"{BASE}/releases/{listed['id']}"
    first = chain.api("GET", path)
    if first != listed:
        raise chain.Stopped("draft changed before reconciliation")
    chain.checked_draft(first, TAG, title, notes)
    expected = {p.name: p.read_bytes() for p in paths}
    expected[chain.SUMS] = "".join(
        f"{digest(data)}  {name}\n" for name, data in expected.items()).encode()
    assets = first["assets"]
    if sorted(asset["name"] for asset in assets) != sorted(expected):
        raise chain.Stopped("draft assets differ from the prepared set")
    for asset in assets:
        data = expected[asset["name"]]
        with urllib.request.urlopen(urllib.request.Request(
                asset["url"], headers={"Accept": "application/octet-stream"})) as reply:
            actual = reply.read()
        if actual != data:
            raise chain.Stopped(f"draft bytes differ: {asset['name']}")
    if chain.guard(TAG, True, root) != 0:
        raise chain.Stopped("draft guard did not pass")
    last = chain.api("GET", path)
    if last != first or unique_draft(chain, first["id"]) != first:
        raise chain.Stopped("draft changed during reconciliation")
    print(f"verified draft id={first['id']}, five archives and SHA256SUMS")


def unique_draft(chain, known_id):
    releases = chain.api("GET", BASE + "/releases?per_page=100")
    matches = [item for item in releases if item["tag_name"] == TAG]
    draft = chain.draft_of(TAG)
    if (len(matches) != 1 or draft != matches[0]
            or known_id is not None and draft["id"] != known_id):
        raise chain.Stopped("expected exactly one draft with the pinned tag and known ID")
    return draft


def run(request):
    if request["repo"] != REPO or request["tag"] != TAG:
        raise ValueError("repo or tag outside the local fixture")
    root = Path(request["root"]).resolve(strict=True)
    chain = load(root)
    directory = Path("dist/release")
    paths = chain.archives(TAG.removeprefix("oracle-v"), directory)
    source = request["source_sha"]
    mode = request["mode"]
    if mode not in ("attach", "verify"):
        raise ValueError("expected attach or verify")
    # The exact staged bytes are part of the Process grant through stdin.
    frozen = request["sha256"]
    tracked = paths + [p.with_name(p.name + ".sha256") for p in paths if "-macos-" in p.name]
    for path in tracked:
        if mode == "verify" and not path.is_file():
            raise ValueError(f"prepared input missing: {path.name}")
        if path.is_file() and digest(path.read_bytes()) != frozen.get(path.name):
            raise ValueError(f"staged bytes changed: {path.name}")
    # Sentinel checked only by the two Python clients. It has no external use.
    os.environ["GITHUB_TOKEN"] = "local-double"
    os.environ.pop("GH_TOKEN", None)
    backend = Double(Path("double.json"), mode == "verify")
    urllib.request.urlopen = backend.request
    chain.WAIT_MINUTES = 0
    if mode == "attach":
        if backend.state["writes"] or backend.state["releases"]:
            raise chain.Stopped("existing operation requires read-only verification")
        code = cli(chain, "wait", "--repo", REPO, "--sha", source)
        if code:
            return code
        return cli(chain, "attach", "--repo", REPO, "--tag", TAG, "--source-sha", source,
                   "--dir", directory, "--root", root)
    try:
        verify(chain, root, source, paths, request.get("draft_id"))
    except (chain.NoVerdict, chain.Stopped, OSError) as exc:
        # Reconciliation has no Oracle CLI exit-status contract.
        print(f"verification failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    with open("double.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        sys.exit(run(json.load(sys.stdin)))
