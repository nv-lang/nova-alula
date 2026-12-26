# Admission journal replay

Run from the root with Nova Oracle 0.1.19 on Linux.

```sh
(cd probes/index_probe && nova build main.nv -o "$PWD/../../target/index_probe")
python3 probes/index_probe/bench.py target/index_probe
```

A fresh process holds the instance lock and queries each deadline once.
Both modes validate the whole journal with the same parser. Full mode
recovers before each query. Indexed mode recovers once per lock ownership
interval. The caller must create a fresh index after every acquisition,
use it for all journal operations and discard it before release.
Only durable appends update it. An uncertain write forces recovery.

One Linux run in development mode, including process startup. Logical input
counts one file read for tail repair and one for replay per recovery. It is
calculated from the fixture size, not physical disk traffic. Time and peak
RSS are measured with GNU time. The machine was shared with other tests.

| Entries | Mode | Journal bytes | Seconds | Peak KiB |
|---:|---|---:|---:|---:|
| 1 | index | 98 | 0.03 | 14380 |
| 1 | full | 98 | 0.03 | 14192 |
| 100 | index | 10700 | 0.02 | 14432 |
| 100 | full | 1070000 | 0.16 | 17564 |
| 1024 | index | 119972 | 0.04 | 17432 |
| 1024 | full | 122851328 | 11.30 | 17836 |
