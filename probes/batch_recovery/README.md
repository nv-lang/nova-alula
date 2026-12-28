# Selective batch recovery

From the repository root on Linux with Oracle 0.1.19 and the locked dependencies:

```sh
out=$(mktemp -d)
(cd probes/batch_recovery && nova build main.nv --strict-effects --toolchain clang -o "$out/wave")
python3 -B probes/batch_recovery/proof.py "$out/wave"
```

Use one existing private local directory per batch. Call `alula.batch_host.run_wave`
with the same batch ID, ordered keys, immutable intents, attempt budget and width
on every restart. Include the operation, deployment and authority identity in the
intent. A changed manifest is a conflict. The host holds the local writer lock
through reconciliation and dispatch. Width bounds admissions per wave after
subtracting unresolved attempts. Calls are synchronous. There is no distributed lease.

The trusted adapter must bind the attempt identity to the receiver operation.
Return `NoSend` only with evidence that the operation was never sent and no
prior sender can still send it. Timeouts and lost responses are uncertain.
Lookup must check an independent receiver record for this exact attempt.
The host checks identity and nonempty fields but cannot authenticate a receiver
on the adapter's behalf. Without a verified receipt an uncertain attempt stays
blocked. Only confirmed results and durable pre-send refusals permit progress.

The fixture uses a separate receiver file, kills the writer after the receiver
append and checks contention and changed intent. Of 100 items, 97 keep their
results, two refusals get a second attempt, and one lost reply is reconciled.
102 admissions yield 100 receiver effects. A separate refusal run exhausts the
budget across restarts. This is a local process-crash test, not a power-loss test.
