# Run a pinned sequence of Process checks

Revision 2 uses Alula 0.38 syntax and the 0.40 executor. It passes
`ProcessRequest.RunIt` directly to the service. It runs one
foreground command at a time through the standard Process party. No application
worker is required. The Python program in this directory is a test fixture.

The [registry](registry.md) declares `ProcessRequest` and `ProcessResult`.
The [machine](check_plan.alula.md) imports them through the `process` service
ID and uses `ProcessResult` in its own `CheckResult` record. Pass the same
registry to `render` to keep these declarations out of generated Markdown.

## Checking executable reads on Linux

Run `python3 -IB probes/check_plan/proof.py /absolute/path/to/alula --trace-reads`
with strace on PATH. The eight scenarios run without tracing. The first
reports elapsed seconds for preparation, resume and replay. A separate
fresh run under strace counts opens and launches only. Tracing itself
can significantly increase wall time, so use the untraced run for timing.
The three successful commands use one executable and
one checkout. Preparation reads the executable once. Resume reads it once
for the manifest and twice per command, at admission and handoff. Replaying
the completed plan reads it zero times and starts no commands.
Only identical program paths, folders, snapshot IDs and program digests
share a single manifest check. No file digest is cached between checks.

## From an owner profile on Linux

Copy [owner.json](owner.json) outside the checkout. The profile is trusted
operator input and grants authority to execute the exact programs listed.
Keep both the profile and package parent under the operator's control.
Never use a profile from a submitted job. Use a private, quiescent checkout
and trusted executables. Adjust the absolute folder and program paths.

```sh
alula pack-checks /srv/check/owner.json /srv/check/verify-42
cd /srv/check/verify-42
alula prepare check_plan.alula.md --id verify-42 --registry registry.md --config executor.toml --input input.json
alula resume verify-42
```

Each entry in `checks` names a grant. Repeated names are distinct positions.
The CLI computes the snapshot and executable digests, expands the ordered
requests and pins the exact input and manifest. It publishes the machine,
registry, input, manifest and config together at a new path and prints the
manifest digest. The directory path is part of the config. Do not move it.
The foreground timeout is 30 seconds per command. Each stream has a 65,536
byte limit. These are the fixed settings of version 1.

For version 2, change `version` to `2` and add this top-level member.

```json
"limits": {"timeout_ms": 1800000, "stdout_limit": 1048576, "stderr_limit": 262144}
```

All three integers are required. The external timeout (1–86400000 ms)
includes time spent waiting inside a command, for example waiting for a
compiler slot. Allow extra time beyond the test runner's own deadline.
Each file limit (0–1048576 bytes) applies independently to each command.
These settings are pinned through the instance configuration.

Starting with Alula 0.40, a version 2 grant can also supply fixed variables.
For example, add this member next to `program`, `argv` and `stdin`.

```json
"env": {"set": {"PATH": "/usr/bin:/bin", "NOVA_HOME": "/srv/check/nova-home"}}
```

Only literal strings are accepted. Names must be portable and unique even
when compared without regard to case. Packing rejects `inherit` and `optional`.
The manifest stores these values in plain text, so keep secrets out of it.
The grant pins the executable named by `program`. If it launches another
tool by path, verify that tool separately and keep the installation immutable.

The answer carries at most 65536 bytes of each stream, hex encoded.
The files `inst.process-N.stdout.v1` and `inst.process-N.stderr.v1` in
the instance directory retain up to the configured limits. For each
stream the journal's `exit1` entry records the stored length, total length
and SHA-256 of the stored bytes. Compare both lengths before treating
a file as complete. A 65537-byte stream with a 1 MiB file limit has a
complete file and a truncated answer. The plan stops at that command.
Check the result and both truncation flags even when the CLI exits 0.

Packing runs no program from the profile. Existing targets are refused.
If the parent sync fails after publication, exit 3 means the directory
already exists and its durability is uncertain. Inspect it before retrying.
After a crash during publication a staging directory may remain. Verify
that its publisher has stopped before cleaning it up.

## Low-level manifest format

Prepare a [private checkout and named grants](../process039/README.md).
The input object carries a plan ID, a caller fingerprint and an ordered array.
Each item uses the machine wire format for a record.

```json
{
  "plan_id": "verify",
  "fingerprint": "revision-42",
  "checks": [
    {"$record":"Check","fields":{
      "name":"whitespace","grant":"head","program":"/usr/bin/git",
      "argv":["diff","--check","HEAD"],"folder":"/srv/check/checkout","stdin":""
    }}
  ]
}
```

Set the manifest's `plan.field` to `checks` and `plan.input_sha256` to the digest
of the saved input bytes. Pin the completed manifest in the executor config.
Run in a private instance directory outside the checkout.

```sh
alula prepare /path/to/check_plan.alula.md --id verify-42 --registry /path/to/registry.md --config executor.toml --input input.json
alula resume verify-42
```

Exit 0 means the CLI delivered a response. Require `finished Passed` and a
complete result list for success. `finished Failed` includes the first nonzero
or truncated completion, even for code 255. A complete zero exit with stderr
continues. The remaining commands have no results because they never ran.

A service refusal goes directly to `Errored`. The snapshot retains earlier
completions. With exit 3 and an unknown request, retain the instance and
reconcile the original operation. Creating a new instance may repeat effects.
For this machine ordinal N maps to `process-N` in the instance journal.
Keep the instance ID and pinned bundle for audit. The returned plan ID and
fingerprint alone cannot authenticate a detached result.

```sh
alula test probes/check_plan
python3 -I probes/check_plan/proof.py /absolute/path/to/alula
python3 -I probes/process039/plan_control.py /absolute/path/to/alula
```
