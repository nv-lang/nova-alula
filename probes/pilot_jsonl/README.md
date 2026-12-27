# JSONL cursor crash proof

On Linux with the pinned Nova SDK, build from this directory and run:

    nova build main.nv -o /tmp/pilot-jsonl-036
    python3 -I proof.py /tmp/pilot-jsonl-036

The probe commits the consumed byte offset and count in a single durable
snapshot. Real process death is injected immediately before replacement
and after durable publication. The input is a small local append-only
fixture. The probe does not run Pilot, handle file rotation, or test a
power cut. Its state is disposable.

## Pilot accounting candidate

Copy Pilot's tests/tokens.py into tests/ in a disposable directory. Generate
tokens.py there with pilot_candidate.py, passing the original tokens.py and
the new destination as arguments. Run pilot_rotation.py with the copied
tests/tokens.py as its argument and ALULA_JSONL_FRAME pointing to the built
binary. Use a fresh database. The test runs the real Pilot reducer and checks
its hourly and daily reports. A replacement found at the old pathname is
rejected before changing the cursor or usage. To rotate, the operator closes the
writer of the old generation, preserves it under a unique archive name
and supplies its final byte size to rotate_codex. Keep the archive until
the function returns. An incomplete final record rolls back the handoff.
A single SQLite transaction saves archive usage, the new cursor identity,
and a receipt. A retry can recover that receipt after the archive is
removed, including after reopening the database. The cumulative baseline
carries forward for the same logical stream. The producer must supply a
sealed archive. Uncoordinated copy-truncate is outside this contract.

The candidate monitor now reads a notice next to the live JSONL file.
Publish the notice atomically as <live-name>.rotation after closing the
old writer and publishing the replacement. Its JSON has archive and bytes
fields. Use a unique archive basename <live-name>.sealed-<generation>.
Keep the paths in a trusted directory and serialize producer rotations.
After the transaction commits, the monitor publishes <archive>.drained
with the same JSON and syncs its directory. The producer may remove the
archive after verifying that acknowledgement. The persisted receipt can
regenerate the acknowledgement after an interrupted publication. The Linux test kills the reader after the SQLite commit and before
acknowledgement publication. It reopens the database, also tests a failed
publication, and compares the committed cursor and usage before retrying.
This wiring is in the isolated candidate. The real producer still needs
to emit the notice and verify the acknowledgement before cleanup.

The producer fixture publishes the notice with file sync, rename and
directory sync. The consumer rejects an archive replacement even when
its bytes and timestamp match. Once a receipt exists, a notice reusing
the archive name with a different sealed length is rejected. The checks
compare the saved cursor, usage and acknowledgement as applicable.

The producer fixture checks both the acknowledgement and the sealed
file identity before cleanup. It keeps an unacknowledged archive and
rejects an incorrect acknowledgement and a replaced archive even with
a correct acknowledgement. This models serialized ownership of a
private directory. The fixture syncs the closed archive before publishing
its seal. It persists the original file identity before the notice. Each
cleanup check starts a separate producer process, which reads that identity
from disk. Successful deletion is followed by directory sync.
