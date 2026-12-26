# BatchPlan replay with shared ordering

Supply a queue executable supporting `--replay SNAPSHOT` with a sibling
`machines` directory. The probe copies both into a temporary directory.
It uses only local replay and requires no running queue service.

    python3 -I probes/queue_order/replay.py /path/to/queue-runner

The check opens the same snapshot with 512 equal keys in two separate
processes and compares the resulting plans byte for byte. It makes no
claim about recovery of an already dispatched external operation.
