# process_snapshot: the sealed input manifest of a Process and its verification

Module `alula.process_snapshot`, one folder is one module and one unit of tests. Linux only (another OS
is a refusal `Unsupported("os", …)`). Tests: `snapshot_test.nv`, a repository written by git itself.

## The API

| Function | What it does |
|---|---|
| `observe(root, program) Fs -> Result[Sealed, SnapshotRefusal]` | reads the tree as it is now and returns the manifest: `Sealed { id, text }`, `text` is the canonical JSON, `id` is `sha256:` + the digest of the text |
| `verify(root, program, sealed) Fs -> Result[Option[Sealed], SnapshotFailure]` | proves the identity of `sealed.text` (`Corrupt` otherwise), reads the tree again and names the first part that differs: `Drift("head" | "index" | "program" | "tree" | "binding", path)`; `Ok(Some(now))` is the only pass` |
| `publish_copy(source, destination, program, expected) Fs -> Result[str, str]` (`copy.nv`) | publishes a private copy of a verified checkout and returns the identity of the destination |

The diagnostic API returns a logical inventory. Failures are `SnapshotDenied`, `Corrupt` and `Drift`.

The executor calls `snapshot_pins(folder, program)` with two absolute paths.
It returns the snapshot ID and the raw SHA-256 of the executable from one
observation. The ID remains identical to `snapshot_identity(folder, program)`.
The 64-digit
lowercase hex ID also covers the raw Git metadata, including the complete index,
repository configuration and object files. An index refresh can invalidate this
ID even when the staged entries match. Only use the output of
`alula snapshot-id DIR PROGRAM` for a named grant.
See the [Process example](../../probes/process039/README.md).

## The published copy (`copy.nv`, Linux only)

`publish_copy` turns the identity of one moment into a checkout the host owns. In order: the source
identity (`snapshot_identity(source, program)`) must equal `expected`; the worktree and the whole `.git`
(raw index, objects, configuration) are copied without git or a shell into `.<name>.alula-publish`
(mode `0700`, kept as the mode of the published root) beside the destination - files are created
`0600`, synced, and then take the mode bits of the source, links are made anew, folders take their
bits last; every file and folder is synced before the rename and the parent folder after it; the copy is proven against the source by
kind, mode bits, size, digest and link target, and its manifest must be the manifest of the source
under the staging root; the source identity is proven again; the destination identity is computed
from that manifest bound to the destination path; the staging tree takes the mode of the source root
and is moved by `renameat2(RENAME_NOREPLACE)`. Nothing is read after the rename.

| `Err` | When |
|---|---|
| `destination not absolute`, `destination not a clean path`, `destination without a name` | the destination is not an absolute clean path |
| `destination nested in the source` | the destination is the source, inside it, or around it - refused before anything is made |
| `destination is a staging name` | the destination ends in `.alula-publish` |
| `destination parent missing`, `destination parent not canonical` | the parent is not a canonical folder that exists |
| `destination exists` | something holds the destination (before the copy, or at the rename) |
| `staging exists` | `.<name>.alula-publish` exists: it belongs to another publisher and is left alone |
| the message of `snapshot_identity` | the source is not sealed (`external metadata`, `invalid snapshot path`, ...) |
| `snapshot mismatch`, `snapshot changed` | the source is not `expected`, before or after the copy |
| `special permission bits <path>` | a setuid, setgid or sticky bit: it is never copied; refused before anything is made |
| `copy differs` | the copy is not the source by bytes or mode bits |
| `sync <path>`, `rename failed` | the disk or the filesystem refused (no `renameat2` on it) |
| `published; parent sync failed` | the copy IS published under its destination; only the sync of the parent folder failed |

Before the copy the manifest and the two inventories must make `expected` together (a tree that
moved between the reads and back is `snapshot changed`). A failure before the rename publishes
nothing and removes only the staging this call made; `published; parent sync failed` is the one
failure after it - the copy is at the destination - and nothing is removed under the staging path. The program is one absolute
file outside the checkout (the host's git): the copy binds the same file under its own root, so the
returned identity differs from `expected` only by the root it names. The published root is `0700`
whatever the mode of the source root (the root mode is not bound). Hard links are not kept (each
file is its own inode); a destination filesystem that lacks `renameat2` fails as `rename failed`.

## What is bound

The manifest is `{"format", "root", "program", "head", "index", "program_digest", "tree"}`; the four
parts are digests of canonical texts, the id covers all seven fields.

| Part | Bound as |
|---|---|
| `head` | the object id HEAD names: a loose ref, a `packed-refs` line, or a detached id |
| `index` | the entries of `.git/index`: path, mode, object id, stage, sorted by path. The stat cache is dropped on purpose: it changes on every checkout without a staged change |
| `program` | the mode bits, size and SHA-256 of the program file, an absolute program or a relative file inside the root |
| `tree` | every entry under the root except `.git`: kind, mode bits (`& 0o7777`), size, SHA-256; a symlink by its target. A removal is a missing line |

So an index-only change (`git rm --cached`, a `git add` of the same bytes back) is a drift when HEAD
and the worktree are whole; a program-only change is `Drift("program")`, reported before the tree; a
removal, an addition, a mode change or a new symlink target is `Drift("tree")`.

The root is one directory the host chose: absolute and canonical (no symlink or `..` on the way). It is
isolated by rule: a symlink may not leave it. The host must prevent concurrent changes.

## What is refused by name (never guessed)

| `Unsupported` | Why |
|---|---|
| `root-not-absolute`, `root-not-canonical`, `root-not-directory` | the root is not the directory the host named |
| `no-git`, `git-not-directory`, `linked-worktree` | not a plain checkout with a `.git` folder; a worktree of another repository is not read |
| `no-head`, `head-form`, `head-ref`, `ref-form`, `ref-utf8`, `unborn-branch` | HEAD is not one object id |
| `index-missing`, `index-header`, `index-version-N`, `index-checksum`, `index-truncated` | the index is not a whole version 2 or 3 SHA-1 index (a SHA-256 repository fails the checksum) |
| `unmerged-entry`, `index-skip-or-intent`, `index-assume-unchanged`, `index-mode`, `index-path` | an entry that hides or stages a conflict |
| `submodule` (a gitlink entry or `.gitmodules`), `nested-git` | the tree contains another repository |
| `content-filter` | a `.gitattributes` with `filter=`: the bytes on the disk are not the bytes git holds |
| `symlink-escapes-root`, `symlink-target-utf8` | the link names a place outside the root |
| `special-file`, `name-utf8`, `name`, `program-path`, `program-missing`, `program-not-regular` | a socket, a fifo, a device; a name that is not a clean relative path |
| `file-too-large` (256 MiB), `too-many-entries` (500 000), `depth` (64) | the limits of one snapshot |

`Unreadable(op, path)` is an I/O failure on the way (`open`, `read`, `fstat`, `lstat`, `readlink`,
`read_dir`, `realpath`).

## The limits

- The logical inventory identifies HEAD by object ID. The Process grant additionally
  binds the bytes of local object files. The host supplies the isolated checkout,
  trusted Git settings, runtime libraries and external program dependencies.
- The walk and the process are two moments. A change between `verify` and the exec is not seen here:
  the host runs the process with the root it verified and verifies again when it needs to know.
- Hard links, mount boundaries, file flags, ownership, timestamps and the directory mode of the root
  are not bound. `core.fileMode` off, case-insensitive filesystems and sparse checkouts (by the
  skip-worktree bit) are out.
- The drift of the tree names the part, not the entry: the manifest keeps the digest, not the lines.

```
nova test src/process_snapshot --strict-effects --timeout 600
```

`copy_test.nv` runs in the same unit.
