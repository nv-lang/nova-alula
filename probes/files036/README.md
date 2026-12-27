# Linux Files executor profile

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
and the library size limits apply. Read returns bytes as hex. The
current WriteIt accepts UTF-8 text. Move and Delete operate only
inside the root. The provider persists results before delivery.

A resumed read replays its saved bytes. Replaying a completed edit does
not mutate the directory. An incomplete admission remains unknown.
This profile does not expose a rotated file identity, directory listing,
or an existence query, and it rejects Files settings on Windows.
