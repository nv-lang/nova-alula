# Foreground Process on Linux

Run `python3 probes/process036/proof.py target/release-cli` from the repository root.
It uses a disposable Git repository and local Python children. No server is involved.

The trusted operator supplies the config and owns the authority directory.
The machine supplies the RunIt request. The config pins the SHA-256 of
the exact UTF-8 bytes of grant.json. The grant is one JSON object with
program (absolute), folder (absolute), argv (array of strings), stdin (text).
All four must match. See proof.py for config generation, start and resume.
Command arguments are passed literally with an empty environment. Only
bind programs, working trees and inputs trusted by the operator. This is
not an OS sandbox. A program such as Git can consult files in its working tree.

A cooperating revoker takes the exclusive flock on authority.lock in that
directory before removing or replacing grant.json. Leave the lock file in
place. The launcher checks the grant again under that lock and holds it
through process creation. Revocation does not stop already started commands.
Changes outside the locking protocol are not serialized.

The executor records admission and a deadline before launch. A completed
process returns code, stdout_hex and stderr_hex, total bytes and truncation
flags. Each retained stream is limited to 65536 bytes. The sample machine
returns only stdout_hex. An interrupted launch without a recorded outcome
stays unknown on resume. There is no automatic retry or detached process
lookup in this profile. Timeout stops the group with 100 ms grace. The
deadline covers launch and execution, not filesystem stalls or an escaped
descendant holding a pipe. The authority directory and instance files must
be protected by the operator.
