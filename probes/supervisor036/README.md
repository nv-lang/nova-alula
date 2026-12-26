# Linux process supervisor

Run `python3 probes/supervisor036/proof.py target/release-cli` in the repository.
The test uses Python, Linux pidfds, loopback and an empty disposable directory.
It does not contact an external service. The test owns its server process,
including cleanup by pidfd in the supervisor crash test.

## Operator contract

Use the same trusted config file in `alula supervise FILE` and
`alula start MACHINE --registry REGISTRY --config FILE --input INPUT`.
Keep the supervisor in a separate process from start and resume. Use a
private authority directory for one profile, owned by the operator. See
[the foreground profile](../process036/README.md) for the exact grant.
Add queue_ms (1 to 60000) and stop_ms (0 to 60000) in milliseconds.
The fixture adds a loopback GET binding and a timer to check readiness.
No shell is involved. No arguments come from the supervisor command line
except the trusted config path.

One supervisor owns one serial execution slot. Additional jobs may expire
while a server occupies it. Admission records the absolute queue deadline.
The worker checks the same config digest and exact grant, persists a run
deadline and rechecks the grant under the authority lock at handoff.
timeout_ms is the execution budget. stop_ms is the grace before forceful
termination. Keep the grant in a directory that children cannot modify.
The executor does not create an OS sandbox, drop privileges or make an
untrusted executable safe.

## Machine contract

ProcessCall groups RunIt, StartIt, StateOf, StopIt and WaitFor. The worker
keeps the Child handle. The machine uses the instance and request key, never
a PID. Started means that OS handoff succeeded. An Observed reply reports
a fresh challenge response or a settled job. A successful readiness check
requires a separate HTTP operation. StopRequested acknowledges durable intent
only. WaitFor reads the settled outcome with the original stream bytes,
counts and truncation flags. Pending waits return code 3 and can be resumed.
The sample checks status 200 and stops the server on both 200 and 503.

A client crash after submission cannot authorize another start. A supervisor
crash after admission can leave the child alive. A restarted supervisor does
not adopt or signal that process by PID. Without a verified outcome the job
remains unknown, even when a start receipt exists. Operator reconciliation
is required. Preserve the private job directory and its journals. Removing
a job or reusing an instance namespace invalidates the recovery guarantee.
