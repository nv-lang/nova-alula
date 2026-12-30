# Migration evidence on prepared instances (Linux)

`alula migration-evidence OLD_DIR NEW_DIR` reads two pinned instances prepared by
the local standard executor and reports the boundary between them. This probe
prepares both sides itself, from the real CLI, and never starts, resumes or
supervises anything; the trusted host is a function of the probe.

- Two private roots (working directories) hold the same instance id of two
  distinct artifacts: `probes/process039/process.alula.md` and the same source
  under another machine name, each compiled and pinned by its own CLI.
- Without evidence: rc 3, JSON `{status: gap, boundary: {instance, from, to}}`,
  each side `{artifact, contract, trace_sha256, snapshot_sha256, events_sha256,
  step, position}`; the snapshot and event digests are the bytes of
  `inst.snapshot` and `inst.events`, the step is the last event's step.
- With `--receipt FILE --trusted-sha256 HEX`, where the host receipt is
  `{format: alula-migration-receipt-v1, decision: migrated, commit,
  boundary}` over that exact object: rc 0, `status: attested`.
- A changed field of the boundary, another instance, swapped sides, another
  decision or format, a bad commit, a wrong or malformed digest, a missing
  receipt: rc 1 with JSON status `invalid`. Wrong arguments give rc 2 on stderr.
- A changed byte of an instance moves the boundary: the old receipt is refused
  and a receipt over the new boundary attests.
- No call changes any file of either root.

```sh
python3 -I probes/migration197/proof.py /path/to/cli
python3 -I probes/migration197/journal.py /path/to/cli
```

An optional second argument to `proof.py` selects a pre-197 CLI for the source.
`journal.py` runs a local timer to completion, then checks corrupted copies.
The host receipt here is synthetic. Production callers must take its digest
from an independent trusted commit record. See [task 197](../../docs/tasks/197-migration-evidence.ru.md).
