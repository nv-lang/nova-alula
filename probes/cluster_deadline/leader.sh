#!/usr/bin/env bash
# Execute inside a disposable Linux network namespace with only loopback up.
set -euo pipefail
umask 077
[[ $# == 3 ]] || { echo "usage: $0 ARCHIVE BUILT_TARGET NEW_DIR" >&2; exit 2; }
[[ $(/usr/sbin/ip -o link show | cut -d: -f2 | tr -d ' ') == lo && $(id -u) != 0 ]] || { echo "need isolated unprivileged loopback" >&2; exit 2; }
archive=$(realpath "$1")
built=$(realpath "$2")
mkdir -- "$3"
cd "$3"
export HOME=$PWD TMPDIR=$PWD
printf '%s  %s\n' ab49b33e70791a08558dfe4d4d7339cce25763a0c4bc0cc678005910b9a5b9de "$archive" | sha256sum -c
tar xf "$archive" tests
mkdir target
cp "$built"/{cluster,node,judge} target/
cp -R "$built/machines" target/
sha256sum target/{cluster,node,judge} > binaries.sha256
run() {
    PARALLEL_FAULT=expire timeout 120 bash tests/live.sh --skip-build --parallel >"$1.log" 2>&1
    grep -F 'exact duplicate after failover' "$1.log"
    grep -F '0 submit traces' "$1.log"
    grep -F 'stop and settle receipts exact after compact/restart' "$1.log"
}
run baseline
# Add a second election BEFORE the expiry proposal, retaining the original
# election after a committed expiry and the loss of the acknowledgement.
python3 - <<'PY'
from pathlib import Path
p = Path("tests/cancel-parallel.sh")
s = p.read_text()
anchor = "submits_before=$(count_submit)"
if s.count(anchor) != 1:
    raise SystemExit("unexpected parallel test")
p.write_text(s.replace(anchor, '''previous=$leader
prior_view=$(revision)
[[ $prior_view == state\\|1\\|* ]]
failover
[[ $leader != "$previous" && $(revision) == "$prior_view" ]]
[[ $(parallel open - - 0) == "$opening" ]]
echo "PASS pre-expiry election $previous -> $leader, original opening and revision"
''' + anchor))
PY
run double
grep -F 'PASS pre-expiry election' double.log
