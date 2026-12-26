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
rejected before changing the cursor or usage. This candidate cannot drain an
archived generation. It does not detect every copy-truncate sequence.
