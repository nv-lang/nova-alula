# The conditional admission of a send: the proof between processes

[Design](../../docs/alula-036.md) · [Проект](../../docs/alula-036.ru.md)

From the repository root with the SDK of Oracle 0.1.19 on `PATH` (the output path is absolute: `nova build` writes it as given):

    (cd probes/admit_probe && nova build main.nv -o "$PWD/../../target/admit_probe")
    sh probes/admit_probe/proof.sh target/admit_probe

`src/durable/admit.nv` gives the right to send to one process, after the intention and the admission are on the disk (`src/durable/admit_test.nv` writes the states of the journal by hand). Here real processes leave them. The transport is the program itself: one send is one line `x` appended to `<dir>/sent` between `admit` and `settle`.

| Case | What is shown |
|---|---|
| 1 | killed with the permission in hand, before the send: `intend`, `admit`, no result; the next process reads `unknown` and sends nothing — with a whole last line too |
| 2 | killed after the send, before the result: the send took place once; the next process reads `unknown` and does not repeat it |
| 3 | a lost reply is recorded as `lost`: the next process learns it, sends nothing; a refusal is its own result |
| 4 | the owner stopped with `SIGSTOP`: the others are refused all along; continued, it sends once and records; the next reads the result |
| 5 | six processes ask at once: exactly one sends, the others read the result or are refused the lock |
| 6 | the same id with another body is a conflict; the same body by another process is the recorded result |
| 7 | a journal torn by a stop: a torn result is not recorded (`unknown`), a torn admission is no admission |
| 8 | a journal that is not the protocol is refused: nothing is sent, the journal is left as it was |

A process that dies in the proof is killed by `SIGKILL` with the permission in hand: the kernel gives the lock back and the journal keeps the admission without a result — the state of the design, section 4, item 4.
