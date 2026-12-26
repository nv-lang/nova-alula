# Linux process supervisor

Run `python3 probes/supervisor036/proof.py target/release-cli` in the repository.
The test uses Python, Linux pidfds, loopback and an empty disposable directory.
It does not contact an external service. The test owns its server process,
including cleanup by pidfd in the observer crash test.
Linux requires a running systemd user manager, delegated cgroup v2 with
cgroup.kill, and systemd-run with DelegateSubgroup and --expand-environment.
The test host uses systemd 255. There is no silent fallback to PID tracking.

## Operator contract

Use the same trusted config file in `alula supervise FILE` and
`alula start MACHINE --registry REGISTRY --config FILE --input INPUT`.
Keep the supervisor in a separate process from start and resume. Use a
private authority directory for one profile, owned by the operator. See
[the foreground profile](../process036/README.md) for the four request fields. The fifth field
in grant.json must be `"lifetime": "managed"`. Keep it out of the machine
input. Hash all five fields together as serialized. The queue refuses
RunIt, including calls with the same executable, arguments, input and
folder as a permitted StartIt. The observer checks StartIt again.
Add queue_ms (1 to 60000) and stop_ms (0 to 60000) in milliseconds.
The fixture adds a loopback GET binding and a timer to check readiness.
No shell is involved. No arguments come from the supervisor command line
except the trusted config path.

One supervisor dispatches jobs for the profile. Each accepted job has
a deterministic transient user service name and a dedicated observer.
The observer starts in the payload subgroup and moves to its sibling
after launching the child. It drains both pipes even if the dispatcher
dies. After the leader exits it uses cgroup.kill on the payload before
joining readers, including descendants which created a new session.
The systemd unit has KillMode=control-group and a final runtime ceiling.
Admission records the absolute queue deadline and Linux boot identity.
Jobs queued on a previous boot cannot launch. Keep the executable and
configuration at stable, protected paths during dispatch.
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

A client or dispatcher crash after submission cannot authorize another
start. If the observer dies, systemd cleans up the unit. Without an outcome
receipt, the status remains unknown even if the operating system reports
no remaining processes. Operator reconciliation is then required. Preserve
the private job directory and its journals. Removing a job or reusing an
instance namespace invalidates the recovery guarantee.

## Windows platform proof

Compile job.c in a scratch directory with the Windows SDK and
`clang -Wall -Werror -O2 job.c -o job.exe`, then run job.exe. The probe
checks atomic membership via PROC_THREAD_ATTRIBUTE_JOB_LIST and closure
of the last job handle on observer death. Both immediate descendants must
be members and both must exit. The test binary starts only copies of itself.
This is a platform test, not a Windows implementation of alula supervise.
The ordinary process path of Nova 0.1.19 assigns a job after spawn. This
is insufficient to guarantee containment of the first descendant.

## Windows owner crash

Use Windows CPython and Nova with the D492 atomic group assignment fix
(tested with 528aeac98). From win_owner in PowerShell run

    nova build main.nv -o "$PWD/owner.exe" --toolchain clang
    python -I proof.py owner.exe

Each of five runs starts two independent Nova hosts. Each host launches a
child which immediately launches a grandchild. The test opens wait handles
to all four live processes before terminating only the first host. Its
two descendants must exit within the wait bounds while the second pair
remains live. Then the second host is terminated and both exits verified.
The helpers also have bounded lifetimes. No global process scan is used.

This exercises Command.start(Tree.Group) on host death. It does not test
Alula admission, CLI recovery or the durability of an external result.

## D492 runtime regression matrix on Windows

Use a disposable Alula checkout, Windows CPython, Clang and an initialized
Oracle SDK. For the tested combination use oracle-v0.1.19 with process.c
from Nova 27d269ec8. NOVA_RT_DIR must point to the matching runtime source
including vendored dependencies. Pass the Nova checkout containing the
historical oracle-v0.1.19 tag. No checkout or tag is modified.

    python -I probes/supervisor036/win_owner/runtime_matrix.py --nova (Get-Command nova).Source --nova-repo D:/path/to/nova

The test rebuilds a small owner against temporary copies. The current
launcher must contain an immediate grandchild. Forced rejection of group
membership must prevent even the child's marker. The historical launcher
with a deliberate delay must reproduce a surviving grandchild. That
fixture exits on its own within ten seconds and the test waits for it.
Finally the unmodified historical runtime must fail to link the real CLI
at nova_proc_group_job_list_v1. An unrelated compilation failure does not
pass this test. Use this matrix when changing the SDK. Ordinary Windows
-Test and -Release builds run the shorter end-to-end CLI crash proof.

## Windows managed profile

Run the dispatcher separately with `alula supervise cfg`. The process
authority directory must be private and reside on local NTFS. Use Oracle
with the D492 atomic group launcher and the additional observer and boot
identity ABI. A dispatcher detached from the CLI launches one observer
per admitted job. The observer retains the Job Object. Windows can still
terminate descendants if the enclosing administrative job is terminated.
The dispatcher rejects unavailable boot identity. The Windows boot API
is optional and dynamically loaded. On unsupported systems the managed
profile fails closed. There is no PID-based fallback.

Run `python -I probes/supervisor036/windows.py target/alula.exe` to check
CLI and dispatcher death, one HTTP readiness effect, reaping after loss
of the observer, and rejection of an envelope from a previous boot.
