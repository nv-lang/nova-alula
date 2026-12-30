# Run a pinned sequence of Process checks

The machine uses Alula 0.38 syntax and the 0.39 candidate executor. It runs one
foreground command at a time through the standard Process party. No application
worker is required. The Python program in this directory is a test fixture.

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
byte limit. This profile covers checks with those limits only.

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
