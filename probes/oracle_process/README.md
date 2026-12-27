# Oracle conformance through the standard Process side

Run from an Alula checkout with a native CLI and a separate, disposable
Oracle checkout. Build Oracle offline first. Load its compiler environment
and point the test at the built CLI and checkout.

    python3 -I probes/oracle_process/proof.py ALULA NOVA ORACLE_CHECKOUT

The probe grants one exact invocation. A Python child supplies an explicit
allowlist of toolchain environment variables to Nova. It runs only
standalone/stdout_hello.nv with clang. The test checks Nova's exit and
verdict. It reopens the same Alula instance and compares the output byte
for byte. A local marker verifies that resume did not execute Nova again.
The Oracle test may build temporary artifacts in the disposable checkout.
No workspace services are involved.

On Windows supply NOVA_VCVARS with the absolute path to vcvars64.bat
from the selected Visual Studio Build Tools installation. The probe passes
it along with the explicitly named environment variables.
