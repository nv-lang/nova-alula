# The lock of an instance: the proof between processes

[Design](../../docs/alula-036.md) · [Проект](../../docs/alula-036.ru.md)

From the repository root with the SDK of Oracle 0.1.19 on `PATH` (the output path is absolute: `nova build` writes it as given):

    (cd probes/lock_probe && nova build main.nv -o "$PWD/../../target/lock_probe")
    sh probes/lock_probe/proof.sh target/lock_probe

The proof runs real processes on a temporary folder of the disk and prints one `PASS`/`FAIL` line per observation (34):

| Case | What is shown |
|---|---|
| 1 | the first process is inside: the second is refused (`refused pid=<pid>`), never enters; after the release the third takes the lock |
| 2 | the owner is stopped with `SIGSTOP` for 3 s: the other process is refused all along (nothing is taken by time), the lock file stays where it was; continued, the owner releases; the next takes the lock |
| 3 | the owner is killed with `kill -9` inside: the kernel releases the lock, the next process takes it in one attempt, at once; the log shows who was inside |
| 4 | six processes race over the lock of a killed owner: every one gets it, the log alternates `enter`/`exit` after the killed owner |
| 5 | the note does not reach the disk: the take fails, no note stays, the lock is given back; an unwritable folder: nothing is written; a note that cannot be read: a refusal with an unknown pid |
| 6 | the sync of a folder entry is checked: the raw `Fs.fsync_dir` of the std answers 0 for a folder that is not there, so the folder is opened first |

The lock is `flock(2)` of Linux on the descriptor of a stable file (`src/durable/lock.nv`; `extern "C"`, since `std.fs` of 0.1.19 has no `flock`). The kernel keeps it while the owner lives and releases it when the owner ends; the note `<name>.owner` says who took it last and decides nothing. The first version of the lock (`create_new` plus a rename of a dead record) was refused in review: two finders could take one lock. The unit tests of one process, with the interleavings of that review made deterministic, are `src/durable/lock_test.nv`.
