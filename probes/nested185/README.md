# One local parent and a terminal child

From this directory on Linux, put the candidate CLI on PATH and run

```sh
alula prepare parent.alula.md --id demo --registry registry.md --config executor.toml --input input.json
alula resume demo --yield-child
# Exit 3 with "child ready child-1". Run the next command in a new process.
alula resume demo
# Exit 0 with "finished Done" and 2.
```

The owner declares `leaf_child = "child.alula.md"` in the config. Use one
`leaf_NAME` per machine with a regular sibling file next to the config.
The filename stem uses ASCII letters, digits, underscores and hyphens.
Prepare expands the source into the stored config and pins its bytes.
Repeat prepare checks the sources again. Resume uses the stored copy.
Each child must finish on start without its own parties. A pending child
requires investigation. Resume never starts it again after admission.

`--yield-child` pauses after a new settlement before delivering the reply.
The next resume can yield at the next child. Without this option the
executor continues automatically. Exit 3 also covers waiting for input
and unknown outcomes. Check the message and the snapshot.

At a free input wait of a nested parent the local owner can use
`alula resume ID --signal NAME FILE --snapshot SHA256 [--yield-child]`.
FILE contains the signal input as JSON. SHA256 is the lowercase digest
of the exact current `.alula/ID/inst.snapshot` bytes. A stale digest
rejects the request under the instance lock. Re-read the snapshot after
an interrupted request. This interface assumes trusted local access.
It supplies no proof of an independent reviewer's identity.

From the repository root run `python3 -I probes/nested185/proof.py /absolute/path/to/alula`
for the regression suite. It uses private temporary instances and simulates
a missing settlement by removing the final journal line in one test.
