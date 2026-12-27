# Durable file changes on Linux and Windows

With the pinned Nova SDK, run from this directory:

    nova build main.nv -o /tmp/file-changes-036
    python3 -I proof.py /tmp/file-changes-036

The library accepts single safe names and a maximum replacement of 64 KiB.
The host supplies a private operator-owned root and a separate private
admission directory. There must be a single ledger for all writers to a
root. Host authentication, per-operation permission and directory
configuration belong to the caller. The root and its ancestors must not
be replaceable by untrusted actors. The library refuses a final symbolic
link or a non-regular file. It is not a general filesystem sandbox or a
file identity API.

The admission binds the root, operation, names and the bytes digest before
writing. Replace is a same-directory atomic publication. Move is a
same-directory rename, followed by directory sync. On Linux delete syncs the
directory entry. On Windows move and delete publish a write-through
rename. Delete hides the old file under a private tombstone until its
receipt is durable. Cleanup after a durable receipt is best effort. A result recorded as durable is replayed. A missing
receipt remains unknown even if the current names and bytes seem to match.
The test injects loss before recording the receipt and verifies that a
new file at the same name survives a retry. The injectable entry point
is only for that proof. The public execution profile still needs typed
Files binding and permission registration.
