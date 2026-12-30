# Foreground Process on Linux

Run `python3 probes/process036/proof.py target/release-cli` from the repository root.
It uses a disposable Git repository and local Python children. No server is involved.

The trusted operator supplies the config and owns the authority directory.
The machine supplies the RunIt request. The config pins the SHA-256 of
the exact UTF-8 bytes of grant.json. The grant is one JSON object with
program (absolute), folder (absolute), argv (array of strings), stdin (text).
All four must match. A fifth field in the grant only, `"lifetime": "foreground"`,
authorizes this exact invocation of RunIt without a supervisor queue.
Use this only for trusted commands that do not detach background work.
The operator classifies the exact invocation. The executor cannot infer
what an arbitrary executable will do. If uncertain use the managed profile.
Old grants without lifetime are rejected. Issue a new grant, recompute
grant_sha256 and start a new instance. Do not edit pinned instances.
Run `python -I probes/process036/lifetime.py PATH_TO_CLI` to check both
accepted and rejected combinations. See proof.py for config generation, start and resume.
Command arguments are passed literally. By default the child starts with an
empty environment. The operator can add an optional `env` object to grant.json.
Recompute `grant_sha256` over the resulting bytes. The machine request stays the same.

```json
{"env":{"inherit":["NOVA_HOME"],"optional":["TMPDIR"],"set":{"LANG":"C.UTF-8"}}}
```

All three sections are optional. Missing required variables block preparation.
An unset optional variable differs from an empty string. Names use ASCII letters,
digits and underscores, with a non-digit first character. Each name may occur
once across the profile, ignoring case. Fixed values must be strings without NUL.
The operator controls executable search paths and other environment-sensitive behavior.

Preparation binds the names, presence and value digests to the instance artifact.
Restore the original values before retrying a pre-launch conflict. A managed observer
must also have matching inherited values. A completed result can be replayed after
variables change. Values supplied in `set` live in the grant. Child output can enter
the journal, and digests can reveal low-entropy values. Use this profile for
non-secret configuration.

Only bind programs, working trees and inputs trusted by the operator. This is
not an OS sandbox. A program such as Git can consult files in its working tree.

A cooperating revoker takes the exclusive flock on authority.lock in that
directory before removing or replacing grant.json. Leave the lock file in
place. The launcher checks the grant again under that lock and holds it
through process creation. Revocation does not stop already started commands.
Changes outside the locking protocol are not serialized.

An empty `program` or `folder` is refused by an input invariant before anything
is launched (`input rejected: invariant 0`). The rest of the restriction stays
with the executor: both must be absolute paths without NUL, `stdin` is at most
1 MiB, and the grant must name the same call. An input that passes the
invariants and differs from the grant is refused at dispatch, after admission.

The executor records admission and a deadline before launch. A completed
process returns code, stdout_hex and stderr_hex, total bytes and truncation
flags. Each stream in the response is limited to 65536 bytes. The sample machine
returns only stdout_hex. An interrupted launch without a recorded outcome
stays unknown on resume. There is no automatic retry or detached process
lookup in this profile. Timeout stops the group with 100 ms grace. The
deadline covers launch and execution, not filesystem stalls. Once the
wait or stop returns, all three pipe tasks share a 500 ms completion
budget. If it expires, the executor cancels those tasks and records
an unknown outcome (pipe-timeout). Resume does not launch again.
The foreground POSIX group cannot terminate a descendant in a new
session. Use the supervised cgroup profile for that requirement. The authority directory and instance files must
be protected by the operator.

## Windows foreground profile

Build with Oracle 0.1.19 (5813ace76) plus the Windows Tree.Group runtime
fix and the nova_proc_group_job_list_v1 link contract. The Windows runner
references the same function that supplies the startup attribute to Nova.
Older runtime archives fail to link even when the version string matches.
A successful link establishes the ABI, not OS support. The OS can refuse
group creation before execution. Both -Test and -Release run the crash test.
Run `python -I probes/process036/windows.py target/alula.exe` on local NTFS.
Use absolute paths with uppercase drive letters and forward slashes for the
authority, program and working directory. Supply the executable's full name.
The profile rejects Linux supervisor settings. Keep the instance and grant
directories private and free of reparse points.

The holder locks byte zero of a stable file with nonblocking CRT _locking.
For managed revocation on Windows take the identical byte lock on authority.lock.
Whole-file publication uses a flushed temporary file and MoveFileExW with
WRITE_THROUGH in the same directory. The owner note is cleared by replacing
its contents. The journal is reopened with write access for FlushFileBuffers.
A torn last line is removed on recovery. A complete invalid line blocks dispatch.

The test kills the actual CLI after an observable command write. It verifies
that a live owner excludes a competing resume, the child exits, repeated
resume returns unknown without repeating the write, and a finished instance
replays binary output. This covers process death, not a power cut or a
network drive. Detached jobs remain Linux-only.
