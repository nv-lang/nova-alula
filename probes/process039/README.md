# Named Process grants on Linux

The host provides a private checkout with a regular `.git` directory and a trusted
executable. Finish all writes, including index refreshes, before taking the ID.
Keep the checkout, program and toolchain immutable for the whole run. Put the
authority directory, instance data and outputs outside the checkout.

```sh
alula snapshot-id /srv/check/checkout /usr/bin/git
sha256sum /usr/bin/git
```

Insert the two lower-case digests into `grant.json`. Add a separate name and
exact argument list for each additional command. Up to 64 foreground grants fit
in a manifest. All entries are checked when the instance is prepared.

```json
{
  "version": 1,
  "grants": {
    "head": {
      "program": "/usr/bin/git",
      "program_sha256": "<sha256sum output without filename>",
      "folder": "/srv/check/checkout",
      "argv": ["diff", "--check", "HEAD"],
      "stdin": "",
      "env": {"set": {"GIT_OPTIONAL_LOCKS": "0"}},
      "lifetime": "foreground",
      "snapshot_id": "<snapshot-id output>"
    }
  }
}
```

Pin the SHA-256 of the exact file in the executor configuration.

```toml
authority = "/srv/check/authority"
grant_sha256 = "<sha256 of grant.json>"
timeout_ms = 1200000
stdout_limit = 65536
stderr_limit = 65536
```

The two stream limits control bytes stored on disk (0 to 1048576 each).
Each answer includes up to 65536 bytes per stream. Its truncation flags
refer to the answer, even when the file is complete. For example, with
a 131072-byte stdout limit and 70000 bytes written, the stored length and
total are both 70000. The answer contains the first 65536 bytes and
`stdout_truncated` is true. See [check plans](../check_plan/README.md)
for the journal fields and the declarative owner profile.

Use the following `input.json` with the machine in this directory.

```json
{"grant":"head","program":"/usr/bin/git","folder":"/srv/check/checkout","argv":["diff","--check","HEAD"],"stdin":""}
```

```sh
alula prepare process.alula.md --id check-1 --registry registry.md --config executor.toml --input input.json
alula resume check-1
```

The selected request must match all five fields. The executor checks the grant
file and selected snapshot again under the authority lock before handing off to
the OS. This lock coordinates cooperating writers. The host remains responsible
for isolation and for preventing changes by unrelated processes. Ambient Git
settings and external helpers must be controlled by the host. See the
[snapshot limits](../../src/process_snapshot/README.md).

The example returns stdout as hex. A completed command can have a nonzero exit
code. Applications should inspect `Completed.code` and the truncation flags.
An uncertain delivery stays unknown until reconciled. The original single-grant
profile retains its four-field request.

## Explain one foreground attempt

```sh
alula process-status .alula/check-1 process-1 --json
```

Use the instance directory, including its original name, on a trusted local
Linux filesystem. This command only reads. It neither takes the writer lock
nor repairs a torn journal. Query a quiet directory or a frozen copy. Changes
detected during observation can make a report unavailable.

Both forms (with or without `--json`) emit `alula-process-status-v1`. The
instance and request identify an attempt. `deadline_ms` is the recorded Unix
deadline in milliseconds. It can be null. The command never returns arguments,
environment variables, stdin or captured output.

| Phase | Reason | Meaning |
|---|---|---|
| before_start | lock, grant, input, deadline | The indicated check blocked handoff to the OS. |
| running | deadline | Launch succeeded and the wait expired. The phase names where the deadline was observed. |
| completed | exit | `exit_code` is the actual program exit, including 124 and 255. |
| unknown | unknown, start_error | Evidence is missing or contradictory, or the OS start call reported an error. |

Exit 0 indicates an identified outcome, including a refusal. Exit 3 requires
reconciliation. Check `gap` for a read or consistency error. A legacy
`NoResult` or a missing completion after admission cannot establish that the
deadline elapsed. Exit 2 indicates incorrect usage. Only a completed process
has a numeric exit code. `termination` is `not_started` for a proven preflight
refusal and `unconfirmed` otherwise. A process exit cannot certify that all
descendants have stopped. Never assume that prior effects were rolled back.

For new phase-specific refusals, the durable word binds the reason, instance
artifact, request, exact request body and deadline together. This provides
consistency checking within the owner's store, not authenticity against an
untrusted writer. The machine retains the previous failure vocabulary.
The [Linux acceptance](phase.py) uses a small compiled test double and strace
to count launches independently of the journal.

## Publish a checkout and pin a plan

Run these commands with a trusted source at rest and a private destination parent.

```sh
pin=$(alula snapshot-id /srv/source /usr/bin/git) || exit 1
alula snapshot-copy /srv/source /srv/check/checkout /usr/bin/git "$pin"
```

Use the printed destination ID in the grant. The root path participates in
the identity. Linux publishes a private copy without replacing an existing
destination. Exit 3 means the rename succeeded but the parent directory sync
failed. Inspect the destination and reconcile its contents before use. A crash
can leave a staging directory. Another publisher will leave it alone.
The host remains responsible for exclusive ownership, filesystem access
and process isolation. A writable checkout can still change after validation.

For [CheckPlan](../check_plan/check_plan.alula.md), add this top-level member
beside `version` and `grants` before hashing the manifest for the executor.

```json
{"plan":{"field":"checks","input_sha256":"<sha256 of the exact input file bytes>"}}
```

The plan pin covers order, repetitions, labels and whitespace. The machine's
`fingerprint` is a caller label. The executor checks the input digest independently.
Each list item uses the typed record encoding shown in [plan_control.py](plan_control.py).
Preparation checks the full list against the named grants. Without the optional
plan member the ordinary per-request grant checks still apply.

## Independent checks

```sh
python3 -I probes/process039/proof.py /absolute/path/to/alula
python3 -I probes/process039/index_control.py /absolute/path/to/alula
python3 -I probes/process039/copy_control.py /absolute/path/to/alula
python3 -I probes/process039/plan_control.py /absolute/path/to/alula
```

The second probe requires Linux `strace` and Git. It counts OS launches, verifies
both Git grants and changes only the index between preparation and resume.
It also tests changes to a working file, Git configuration and a loose object.
