# Oracle draft release rehearsal

This is a Selectel orchestration fixture for Alula `bd8a51e`. Run it in
a private directory with the network disabled and a clean environment.
The fixture uses the foreground Process service with a grant pinned by
SHA-256. Alula durably prepares the input and dispatches on resume. The
machine returns a typed receipt with the child exit code and captured
streams. `finished Done` means the process returned a receipt. Read the
receipt's exit code for the result of the command.

The adapter runs Nova's Python `wait` and then `attach` against a
persistent in-process double. Its only remote-shaped calls are intercepted
by that double. The three packaging responses come from the double and
are filtered by head SHA and event. The five archive files contain
descriptive fixture bytes. The two macOS checksum sidecars bind their
distinct fixture bytes. The actual release scripts, guards, workflows,
notes and pages come from the Nova checkout.

Prepare verification as a separate read-only instance using the same staged
inputs and the draft ID if available. The adapter checks the source, tag,
notes, reviewed pages, live-shaped description, draft identity, archive
bytes, SHA256SUMS and the upstream platform guard. It rereads the same ID
and checks that the draft and the exact-tag listing agree with the first
read. An incomplete draft requires an explicit operator decision. The
adapter exposes one attach attempt per local draft and has no recovery
path that writes. The double persists each write before injecting a lost
response.

## Replay

Supply an Alula executable built from `bd8a51e`, a detached Nova checkout
at `48dd80f2982cf3f9525047acc00d79f6382c1331`, a detached checkout of the
review-only fixture child and an empty log directory. On Selectel the child
is `587c942688ad179c9922cc332d5d28ad9f57766b`. Its diff is in the
evidence directory. The precise base fails the upstream page-review
check. The child corrects the two README blob IDs and marks the review
record as synthetic.

From this directory on Selectel:

```sh
sudo -n unshare -n -- runuser -u "$(id -un)" -- \
    env -i PATH=/usr/bin:/bin GIT_ALLOW_PROTOCOL=file \
    python3 -B proof.py /absolute/alula /absolute/nova-base \
    /absolute/nova-fixture /absolute/empty-log-dir
```

The proof saves each typed Process receipt, decoded Python output and
persistent double state outside the candidate worktree. It checks repeat
prepare/resume, a foreign tag target, a packaging run for another SHA, a
wrong requested SHA, a missing archive, loss after draft creation and
loss after the final upload. The read-only checks cover a missing or
partial draft, duplicate drafts, a different draft ID, a foreign tag
target, a failed asset read, a same-size byte replacement and changed
metadata between reads.
