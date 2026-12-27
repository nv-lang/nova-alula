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

## Two consecutive rotations

The same logical stream is handed off twice. For each handoff, the
test kills the reader after the SQLite commit and before acknowledgement
publication. Both sealed archives have equal byte lengths and distinct
names. A restarted fixture producer rejects the first acknowledgement
placed at the second acknowledgement's path, then removes the original
second archive once the correct acknowledgement is present. The reader
regenerates that last acknowledgement byte for byte from the reopened
database after both the acknowledgement and archive are gone.

The test checks the live file identity, byte offset and cumulative
baseline after both crashes and recoveries. A CRLF record advances the
cursor by its wire length, and an incomplete record advances it only
after its newline arrives. The final hourly and daily reports contain
132 tokens for the test stream. The database total is 142, including
the 10 tokens from the independent worker fixture in Pilot's pinned test.

This exercises the actual pinned Pilot accounting reducer and models
the writer with a synthetic producer in a private directory. As
confirmed by integrator `thr_385zkvxwpb`, the real writer is not connected.
The end-to-end handoff with that writer remains unverified.

### Repeat on Linux

With Nova Oracle 0.1.19 loaded, run from the Alula checkout containing
this test. Set `pilot_repo` to a local Git checkout containing the pinned
Pilot commit. The build uses a Git checkout because the probe's Nova
manifest uses a repository-relative Alula dependency.

```sh
set -eu
pilot_repo=/absolute/path/to/pilot-repository
pin=cccf39e817027656a2bb367ad529d8cc9e172228
probe="$PWD/probes/pilot_jsonl"
scratch=$(mktemp -d)
mkdir "$scratch/tests"
git clone --shared --no-checkout . "$scratch/alula"
git -C "$scratch/alula" checkout --detach 25f768f
(cd "$scratch/alula/probes/pilot_jsonl" && nova build main.nv -o "$scratch/frame")

git -C "$pilot_repo" show "$pin:scripts/tools/carina_pilot/tests/tokens.py" > "$scratch/tests/tokens.py"
git -C "$pilot_repo" show "$pin:scripts/tools/carina_pilot/tokens.py" > "$scratch/upstream.py"
python3 -I "$probe/pilot_candidate.py" "$scratch/upstream.py" "$scratch/tokens.py"
python3 -I "$probe/proof.py" "$scratch/frame"
ALULA_JSONL_FRAME="$scratch/frame" timeout 30s python3 -I "$probe/pilot_rotation.py" "$scratch/tests/tokens.py"
```
