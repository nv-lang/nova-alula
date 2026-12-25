# The engine over the files of an instance: the proof on a real process

[Design](../../docs/alula-036.md) · [Проект](../../docs/alula-036.ru.md)

From the repository root with the SDK of Oracle 0.1.19 on `PATH` (the output path is absolute: `nova build` writes it as given):

    (cd probes/engine_probe && nova build main.nv -o "$PWD/../../target/engine_probe")
    sh probes/engine_probe/proof.sh target/engine_probe

`src/durable/engine_disk.nv` gives the engine the effects `Journal` and `Store` on the disk of one instance. The contract of the effects is not changed: a handler that cannot write stops the process (the head of `src/engine/effects.nv`). Only a write that is `Durable` lets the engine go on. The machine of the probe ignores every event; the `Link` counts its sends in `<dir>/sent`.

| Case | What is shown |
|---|---|
| 1 | a sound start: the journal and the snapshot are on the disk, the lines are whole; a new engine resumes from the files |
| 2 | a journal line that stops half-way to the file: the process stops, the snapshot is not saved, nothing is sent; a sound start over the same folder goes on and the torn line is gone |
| 3 | a snapshot whose folder entry is not synced: the journal line of the step is on the disk, the process stops at the save, before any send |

Not shown here: a send that follows a committed step (the machine sends nothing). That is the proof of the executor on the CI machine, the next step.

The proof made two things visible on the way: `append_synced_broken` wrote its half synced through a whole write when the journal did not exist yet, and answered `Ok`; it opens the file for an append now, created or not, and writes the half without a sync.
