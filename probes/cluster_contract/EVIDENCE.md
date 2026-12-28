# Recorded inputs and controls

Run on 2026-12-28 with Nova 0.1.19 from the supplied environment file.
The Alula working source base was
`1e4104c489567e006ec70653a4002924490734db`.
The supplied CLI and the clean CLI rebuilt from that commit are independently
identified below.

| Input | SHA-256 |
|---|---|
| Contract document | `37a2c7d7c06f59047d5abbd3b1de750ca2dad966e95533fd18edfa9e413780ab` |
| Cluster archive 2bf0095a68777678166660e224505ab5501877df | `3e8e823ed525721090a87c20ab223aee7ca44af5603caedb33906b13b7dd160e` |
| Public Alula 8ad4c72a CLI | `a9663167eb46efaeb51f1fcfe9c5d99b52ccf53e93040676a71809e6b1e35892` |
| Supplied integrated CLI | `c5014cce8f85ac0c8ab5fc85f5816589f212063c18aefabf469aab60caad032a` |
| Supplied generated HTTP host | `f9f273dff8d34cccf940e076d72998bb81622d59c00f2f8d8b255fb564af0e13` |
| Delivery source | `9e0d7f8badace9c95ff059b586cf69cb04979e6d9cdb29720f4d9139d016cdc` |
| Registry | `209ba5a1936532a54c9a06ad13e4cbd538609d7f97f87a588d3b06a2fd29a949` |
| Journal | `728700484c6fc8396dc3de60406a488eb505c26e69f702b80929a15fe5a82bcd` |

All three Delivery compilations report contract
`sha256:4df6ecacfde444364fb323b18397c6ed63cd0afb0c58ae0f22560c8b55bff2e6`.

| Compiler | Delivery artifact |
|---|---|
| Public 8ad4c72a CLI | `sha256:46ca002571a0e8c72f4ffc8200e0e68c1658cf6eeb4e553b214ddb8204401364` |
| Supplied integrated CLI | `sha256:d9cdcc63012e1407fc273e3883714bd436015f0b019c905453cc242fdd50c6a7` |
| Clean 1e4104c source build | `sha256:2ca00d7856c75c9cf986994876c430d6b14151e3562a14bc3dc0820ac225f9fe` |

The clean and integrated CLIs both emitted Delivery JSON with SHA-256
`88d5d83428eae72c47162d7f0d4eaeb4a90ad663ce46dc2d68d62c7bd70e30da`.
The artifact digest also includes the executor implementation identity.
The stock public host rejected the integrated pin with exit 101 and
`assert failed: delivery_pinned(expected)`.

The full replay returned 0. Its status file records exit 0 for Cluster
runtime, host build and host check, the integrated signal and three deadline
fixtures, both integrated Delivery compiles, Alula recovery, and admission
build and proof. The early-deadline mutation returned 1 at step 4
(`expected Expiring, got Running`). The stock-pin mutation returned 101.
The rebuilt public host binary SHA-256 was
`b62000dcf018fed51a90a03f5e9abb309195c6b90a58a8139dcfe7b29fffb90e`.

Selected output from the local runtime and host runs:

```text
41 of 41 tests passed
PASS host timer: stale_owner old_wait=preserved duplicate=read late=stale_wait
PASS signals: same=unchanged missing=ignored again=opened check=opened renew=opened call=closed restart=2 orders=1 claims=1
PASS sender: two crash windows, same receipt, no second wake permit
PASS parent extended=false refused=false first=0 children=2 consumed=2 final=1
PASS parent extended=true refused=false first=1 children=3 consumed=3 final=1
PASS missing slot / checksum corruption
PASS local Runtime SDK
151 of 151 tests passed
PASS Delivery: direct, reconciled, replay and invalid histories
PASS Deadline engine: boundary, before, cancel and late complete, settlement, foreign id, success
```

Local Alula fixture excerpts:

```text
PASS 5 exactly one of the six sent
PASS 5 the transport has one line
PASS 5 the journal is one of three lines
PASS 6 a conflict between processes
admit proof: all passed
PASS wrong receipt: all eight field mutations stayed HTTP 202 unknown, one dispatch
PASS GET with valid receipt: cached HTTP 202, persistent snapshot unchanged
PASS valid receipt: explicit resume returned HTTP 200 result 457, durable with one dispatch
PASS CLI recovery: wrong receipt stayed unknown, valid receipt completed with one dispatch
```

The isolated candidate host rebuilt from the clean `1e4104c` archive
passed 151 policy tests and the local host check, including Delivery and
Deadline. Its candidate CLI binary SHA-256 for this run was
`8dc47a7b4e90ff6921bb1f9a36c93ac78a87a24113f1b19d2a9ebf016a497065`.
The source diff is one line in the scratch Cluster copy, replacing the
public artifact with the clean candidate artifact printed above. The
positive run and each one-field mutation had these exit codes:

```text
candidate            0
public-artifact    101
integrated-artifact 101
wrong-contract      101
```

All three candidate-host negatives stopped at
`assert failed: delivery_pinned(expected)`. See [commands and limits](README.md).
