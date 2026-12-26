# JSONL cursor crash proof

On Linux with the pinned Nova SDK, build from this directory and run:

    nova build main.nv -o /tmp/pilot-jsonl-036
    python3 -I proof.py /tmp/pilot-jsonl-036

The probe commits the consumed byte offset and count in a single durable
snapshot. Real process death is injected immediately before replacement
and after durable publication. The input is a small local append-only
fixture. The probe does not run Pilot, handle file rotation, or test a
power cut. Its state is disposable.
