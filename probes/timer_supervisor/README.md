# Timer supervisor: `poll-timer` and `tools/watch_timers.py`

Real CLI checks from an empty private directory on Linux. No service, no test hook:
the fixture is `probes/deadline` (one Timer), its copy with two consecutive timers,
and the bytes of `.alula` read before and after every call.

```sh
python3 -I probes/timer_supervisor/proof.py "$PWD/target/alula"
```

`alula poll-timer ID` opens the instance under `.alula` of the current directory,
advances at most one timer and returns at once.

| code | meaning | stdout |
|---|---|---|
| 0 | nothing to do: skipped, or the machine completed | empty |
| 3 | pending | `wake UNIX_MS` for the sole timer, otherwise `pending` |
| 4 | busy: another owner holds the instance | — |

Only a sole timer is advanced. Prepared work, another pending request, a finished
instance, a broken directory and an invalid journal are left byte for byte.

`tools/watch_timers.py /abs/alula [--once] [--interval-ms 1000] [--workers 4]`
runs in a private working directory. See [the supervisor guide](../../docs/watch-timers.ru.md).
The integration test checks the durable journal, snapshot and events before and after the
deadline, two consecutive timers, prepared and busy instances, invalid journals, concurrent
passes, SIGKILL and restart with two observers, and timers added after startup.
