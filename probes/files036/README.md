# Native Files executor profile

Build the native CLI with the pinned SDK and run:

    python3 -I probes/files036/proof.py target/alula

The operator config pins files_authority and files_grant_sha256. In
that private authority directory, files.json contains root and calls.
Root is an absolute trusted directory with stable trusted ancestors.
Calls is a list of exact permissions, for example:

    {"root":"/srv/series","calls":[{"op":"ReadIt","fields":{"name":"events","offset":0,"limit":4096}}]}

Use one authority per root. Use the same file-right lock when revoking
a grant, and replace the grant while holding that lock. The machine
request contains operation fields only. Its shape must match the
registry and the exact permission. Direct file names, regular files,
and the library size limits apply. Read returns bytes as hex and an opaque file identity from the same open handle. The
current WriteIt accepts UTF-8 text. Move and Delete operate only
inside the root. The provider persists results before delivery.

A resumed read replays its saved bytes and identity. Replaying a completed edit does
not mutate the directory. An incomplete admission remains unknown.
ExistsIt tests one named regular file. Missing is false, while links and
special entries are refused. ListIt checks a pinned list of up to 128
distinct names, returns the existing ones in request order and does not
enumerate names outside the grant. These observations are replayed from
the journal on resume. This is a listing of the approved names, not an
unfiltered scan of a directory. A reader can distinguish a sealed file from its replacement even when size
and modification time match. Keep the sealed file until the cursor and
its results are committed. The identity does not prove content immutability. On Windows use drive-absolute paths with forward slashes,
a private local NTFS root and lower-case file names. DOS device names
are refused. This implementation opens without following reparse points,
checks the opened handle, and reads only from that handle. Windows
deletion publishes a write-through rename to a private tombstone. Its
cleanup is best effort after settlement. An uncertain edit keeps the
tombstone for reconciliation.

Windows -Test and -Release also run this proof. The disposable test host
needs permission to create a symbolic link. The executor does not require
that permission at runtime.
