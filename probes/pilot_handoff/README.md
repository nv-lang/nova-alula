# Pilot successor handoff

The integration seam uses the Pilot key (session, predecessor). The
predecessor is first for Start and the previous run's basename for Next
or Park. The test binary uses a caller-supplied stable intent identifier
and request body. The host must persist both before attempting handoff
and reuse them when recovering. The enclosing session and resource
directories must be private.

From this directory with the pinned Linux Nova SDK:

    nova build main.nv -o /tmp/pilot-handoff-036
    python3 -I proof.py /tmp/pilot-handoff-036

A reservation allows one stable intent to proceed to the admission
journal. Recovery may reacquire the same reservation. A transport call
requires the journal's live permit. An unknown result after admission
does not allow another call. Reuse of an admitted identifier with a
changed body is a conflict. The fixtures terminate the process after the
claim, after admission, and after the mock transport call. They also
exercise a recorded lost response and twelve concurrent replays.

The mock transport appends one durable record per send. The probe does
not call bb, change Pilot or prove the behavior of an external provider.

## Replay through Pilot and the bb double

The frozen Pilot fixture from the integrator must contain intent.py,
tests/handoff.sh and target/pilot. Run:

    bash pilot_integration.sh /path/to/frozen /tmp/pilot-handoff-036

The script copies the fixture and redirects its one delivery point
through Alula. The launched executable is the bb double created by
handoff.sh in the disposable test directory. Alula passes the frozen
body bytes over the child stdin and records the delivery outcome.
The test repeats the original Pilot recovery and additionally invokes
the gate directly after a lost response. Exactly one Start and one Next
reach the double. The production integration remains a separate change.
