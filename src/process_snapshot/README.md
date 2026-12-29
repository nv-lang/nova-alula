# process_snapshot: the sealed input manifest of a Process and its verification

Module `alula.process_snapshot`, one folder is one module and one unit of tests. Linux only (another OS
is a refusal `Unsupported("os", …)`). Tests: `snapshot_test.nv`, a repository written by git itself.

## The API

| Function | What it does |
|---|---|
| `observe(root, program) Fs -> Result[Sealed, SnapshotRefusal]` | reads the tree as it is now and returns the manifest: `Sealed { id, text }`, `text` is the canonical JSON, `id` is `sha256:` + the digest of the text |
| `verify(root, program, sealed) Fs -> Result[Option[Sealed], SnapshotFailure]` | proves the identity of `sealed.text` (`Corrupt` otherwise), reads the tree again and names the first part that differs: `Drift("head" | "index" | "program" | "tree" | "binding", path)`; `Ok(Some(now))` is the only pass |

The diagnostic API returns a logical inventory. Failures are `SnapshotDenied`, `Corrupt` and `Drift`.

The executor calls `snapshot_identity(folder, program)` and
`snapshot_verify(folder, program, id)` with two absolute paths. Its 64-digit
lowercase hex ID also covers the raw Git metadata, including the complete index,
repository configuration and object files. An index refresh can invalidate this
ID even when the staged entries match. Only use the output of
`alula snapshot-id DIR PROGRAM` for a named grant.
See the [Process example](../../probes/process039/README.md).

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
