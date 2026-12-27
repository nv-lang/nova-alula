#!/usr/bin/env bash
# Measure isolated native CLI probes on Linux with GNU time.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
cli=$(realpath "${1:?native CLI}")
out=$(mktemp -d "${2:?existing output directory}/acceptance036.XXXXXXXX")
runs=${3:-3}
cd "$repo"
printf 'probe\trun\telapsed_seconds\tpeak_rss_kib\texit\n' >"$out/results.tsv"
for pair in process036 files036 agent036 poll036; do
    for ((i=1; i<=runs; ++i)); do
        stamp="$out/$pair.$i"
        rc=0
        /usr/bin/time -f "%e\t%M\t%x" -o "$stamp.time" \
            python3 -I "probes/$pair/proof.py" "$cli" >"$stamp.log" 2>&1 || rc=$?
        if ((rc != 0)); then cat "$stamp.log" >&2; exit "$rc"; fi
        printf '%s\t%s\t%s\n' "$pair" "$i" "$(cat "$stamp.time")" >>"$out/results.tsv"
    done
done
cat "$out/results.tsv"
printf 'logs: %s\n' "$out"
