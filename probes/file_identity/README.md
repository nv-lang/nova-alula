# File identity across rotation

Build `main.nv` from this directory with the pinned SDK, then run
`python3 -I probes/file_identity/proof.py <binary>` from the repository root.
The proof renames an open regular file and creates an equal-size replacement
with the same modification time. The opened handle and the sealed name must
still yield the old identity and bytes, and the replacement must yield a new
identity and its own bytes.

The profile covers local little-endian Linux and local Windows NTFS.
Identity is scoped to the local filesystem. Keep an archive until its
consumption is durable. A file identifier alone provides no guarantee against
identifier reuse after deletion.
