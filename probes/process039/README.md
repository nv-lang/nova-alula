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

## Independent checks

```sh
python3 -I probes/process039/proof.py /absolute/path/to/alula
python3 -I probes/process039/index_control.py /absolute/path/to/alula
```

The second probe requires Linux `strace` and Git. It counts OS launches, verifies
both Git grants and changes only the index between preparation and resume.
It also tests changes to a working file, Git configuration and a loose object.
