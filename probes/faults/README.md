# Alula 0.38 · The crash matrix (`alula test --faults`, tasks 183 and 192)

Linux, Python 3, OpenSSL. The matrix is the existing probes on a real CLI: the six cut points of
[probes/service037/faults.py](../service037/faults.py) (the GitLabStand create operation against a local
TLS receiver) and [probes/deadline/proof.py](../deadline/proof.py) (watch and resume contend for one
open timer, the term passes, an old snapshot with a new tail, an interrupted admission).

```sh
cli=/path/to/alula
python3 -EsB tools/fault_matrix.py record --cli "$cli" --out probes/faults/scenarios/NAME.json
python3 -EsB tools/fault_matrix.py replay probes/faults/scenarios/NAME.json --cli "$cli"
python3 -EsB tools/fault_matrix.py mutate  probes/faults/scenarios/NAME.json --checker "$cli test --faults"
"$cli" test --faults probes/faults/scenarios/NAME.json
```

## The cases

| case | the stop | outcome | admissions | sends at the receiver | changes at the receiver |
|---|---|---|---|---|---|
| before-send | the grant is withdrawn after the durable prepare | denied | 0 | 0 | 0 |
| before-commit | SIGKILL after the receiver accepted, before it committed | Unknown | 1 | 1 | 0 |
| after-commit | SIGKILL after the receiver committed, before the reply | Unknown | 1 | 1 | 1 |
| lost-reply | the reply never comes | Unknown | 1 | 1 | 1 |
| success | none | finished | 1 | 1 | 1 |
| rollback-control | **mutant**: the image of the sender from before the admission is put back | the duplicate is detected | 2 | 2 | 2 |
| deadline-race | eight checks of the deadline probe | passed | — | — | — |

Every case but the first ends with two resumes started together (one owns the instance, the other is
refused) and a last resume. The reference is `fault_cases()` in [src/alula_cli/faults.nv](../../src/alula_cli/faults.nv):
it is read from the table of the machine (one appeal, one request, one winning outcome), not from a run.

## The record

A record (`kind: alula-faults`, version 1) keeps the digest of the CLI and of the probes, the ordered
cut points, the time of every case, the counters of the sender (admissions, the `intend` and `admit`
lines of the journals) and of the receiver (sends, reads, changes), and the command of the replay.
`alula test --faults <record>` prints one line per case and `N of M fault cases passed`; the code is 0
when every case is as the reference says (a mutant passes when its duplicate is detected), 1 when a
case differs, 2 when the file is not a record. A second send of the one request, a change at the
receiver without its send, a send without an admission are named before the counts.

- `replay` runs the matrix again and compares it with the record: 0 the same, 1 a defect (the first
  failure is kept beside the record as `<name>.first-failure.json`), 2 the environment (no CLI, a CLI or
  a probe with another digest).
- `mutate` puts eight faults into a good record one by one (a second send, a second admission, a change
  without a send, a lost reply written as finished, a dropped case, a case twice, a dropped check, no
  command of the replay); the checker must refuse each one.

This is a local process-crash matrix with stops at fixed cut points; it is not a power-loss test and it
does not stop the coordinator inside `src/parallel.nv` (task 192).
