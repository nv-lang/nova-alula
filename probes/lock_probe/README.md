# The lock of an instance: the proof between processes

[Design](../../docs/alula-036.md) · [Проект](../../docs/alula-036.ru.md)

From the repository root with the SDK of Oracle 0.1.19 on `PATH`:

    (cd probes/lock_probe && nova build main.nv -o ../../target/lock_probe)
    sh probes/lock_probe/proof.sh target/lock_probe

The proof runs real processes on a temporary folder of the disk and prints one `PASS`/`FAIL` line per observation:

| Case | What is shown |
|---|---|
| 1 | the first process is inside: the second is refused (`held <pid>`), never enters; after the release the third takes the lock |
| 2 | the owner is killed with `kill -9` inside: the file stays, the next process replaces the dead owner in one take (its answer names the replaced pid), at once, without a grace period |
| 3 | six processes race: every one gets the lock, the log alternates `enter`/`exit` |
| 4 | the owner died between the file and its record (an empty record): it is held for the grace period, then replaced |
| 5 | the record does not reach the disk: the take fails, no file stays, the next take is free; an unwritable folder: nothing is written |
| 6 | the sync of a folder entry is checked: the raw `Fs.fsync_dir` of the std answers 0 for a folder that is not there, so the folder is opened as a directory first |

The lock is `create_new` (O_EXCL) plus the record of the owner (`pid`, its start time from `/proc`, the boot id, a token); `std.fs` of 0.1.19 has no `flock`. A killed owner releases nothing: the next finder reads a dead record and replaces the file by one rename. The unit tests of one process are `src/durable/lock_test.nv`.
