# Parallel catalog of Cluster 6d7ae999

Independent acceptance of the catalog of Parallel expectations after
`docs/tasks/parallel-catalog.md` of the supplied Cluster tree
`6d7ae999b3f6720f8d6056f54cdb0eb33a3518c0` (the document is not part of this checkout).
Nothing is built: the supplied `directory/target` (`cluster`, `node`, `machines`) is
copied, hashed and run. Requires Linux, Bash, Python 3, jq, `sudo -n`, `unshare`, `setpriv`
and the Oracle 0.1.19 environment for the version line only.

```sh
source ~/.bb-scratch/alula-0.35.2/env.sh; export PATH=$HOME/.local/bin:$PATH
parent=$(mktemp -d)
bash probes/cluster_catalog/proof.sh "$parent/evidence"
cat "$parent/evidence/summary.log"
```

The wrapper checks the SHA256 of the archive, copies the binaries and enters a new
network namespace: root brings up loopback and `setpriv` drops to the calling user with
`--no-new-privs` before [the scenario](leader.sh) starts. Only loopback exists, twelve
nodes at most run at a time, every CLI call is under `timeout`, and all nodes are killed
by PID on exit. Ports 22000–22002 (`catalog`), 22110–22112 (`first`), 22210–22212
(`second`) and 22310–22312 (`third`) are free inside the namespace. One run takes
about 25 seconds. No live service is touched.

## What is checked

| Step | Expected | Observed |
|---|---|---|
| 1 | `first` opened twice through the catalog: same receipt bytes, one position, plain open returns the same bytes | end=1, scan `1:deadline_pending` |
| 2 | `first` killed and rebuilt on the same ports with empty disks, opened with `PARALLEL_DEADLINE=1`: scan gives `stale_opening`, consume key stays at revision 1 | three foreign-hash `put-if-` writes on the leader answered `stale_opening`; the real hash with revision 0 answered `busy` |
| 3 | coordinator SIGKILLed while registering `second`: position 2 exists, target holds no job, old pass boundary hides it; retry with the same parameters returns the same opening without a new position; catalog restart on the same disks keeps end and positions | exit 137, `scan 0 64 1` visits one, fresh scan `2:job_not_open`, end=2 |
| 4 | two `watch` processes by the catalog address alone: `second` reaches revision 2 before any manual scan, replaced `first` stays at revision 1, manual scan returns `stopping` and writes nothing again | stop record `state=stopping reason=expire` |
| 5 | explicit registration of replaced `first` adds position 3; position 1 stays `stale_opening` | end=3, scan `1:stale_opening,2:stopping,3:stopping` |
| 6 | six simultaneous catalog opens of `third`: one receipt, one position; three repeats do not move the end; pages with `more`/`next`; `through` above the end is `invalid_cursor` | end=4 |
| 7 | both watches alive until SIGTERM, pending `third` untouched, end=4 | watch stdout and stderr empty |
| 8 | every group restarted on its disks: receipts, scan outcomes and end unchanged | end=4 |

A stopped job is the second revision of its consume key: `state|2|stop1~<left>~<right>~<body>`.
That is what the scenario treats as "revision 2". The catalog end is the revision of the
catalog group's main register, read as `state|<end>|` through `node view` of the digest
`parallel-directory/1/catalog/0`; positions are the same digest with the position number.

## Notes on the coordinator loss

The coordinator writes the catalog position and then the target group about 60 ms
apart; a kill that waits for the position to be readable arrives after both writes.
The scenario watches the catalog leader's journal file, which grows in the round that
proposes the write, and sends SIGSTOP within about one millisecond. The coordinator is
then provably still waiting for the catalog answer. The scenario asserts that the target's
open key is still `state|0|` at that moment and fails otherwise (rerun), then sends SIGKILL
and requires exit status 137. The first scan after that sees position 2 as `job_not_open`:
the hint alone creates nothing.

## Boundaries

* `watch` prints nothing by design; the watches are judged by the revisions they cause.
* Loopback on one machine, one Nova worker per node, `serve` mode without mTLS.
  A network partition between machines is not modelled.
* `put-if-` is exercised through the node protocol only as refusals. An accepted
  conditional write out of band would stop a job without the host and is not attempted.
* The proof passes only with the final line `PASS local cluster parallel catalog`.
