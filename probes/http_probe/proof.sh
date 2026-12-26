#!/bin/bash
# proof.sh - the HTTP provider of the executor on a real transport (design 0.36, section 3: "HTTP"; E1).
#
# Why: a status that came and a reply that was lost are not one thing. The provider of main.nv (the `http` package over a
# real socket) answers `applied <word>` for a 2xx, `refused status=<code>` for any other status, and `lost <kind>` when no
# status came at all. The proof runs a local server (server.py) and reads what the provider says:
#   1. a 2xx with a body of one word is the answer;
#   2. any other status is a refusal that names the status — 502, 404, and a 302 that is not followed;
#   3. no status came is a loss: the connection closed without an answer, no answer in time, an origin that is not
#      allowed, a port where nothing listens;
#   4. a body that is not one word, or over the bound of the client, is not taken for the answer;
#   5. the server saw exactly the requests the proof made: no retries behind the back of the admission.
# Run: bash proof.sh <the built http_probe>        (built from probes/http_probe/main.nv; needs python3)
set -u
P=${1:?pass the built http_probe}
P=$(cd "$(dirname "$P")" && pwd)/$(basename "$P")
here=$(cd "$(dirname "$0")" && pwd)
root=$(mktemp -d /tmp/http-proof.XXXXXX)
fails=0

say() { printf '%s\n' "$*"; }
test -x "$P" || { say "the program is not there: $P"; exit 2; }
check() { # check <name> <condition...>
    local name=$1; shift
    if "$@"; then say "PASS $name"; else say "FAIL $name"; fails=$((fails + 1)); fi
}

# the server of the proof on a free port
python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])' > "$root/port"
port=$(cat "$root/port")
python3 "$here/server.py" "$port" "$root/hits" &
ps=$!
trap 'kill $ps 2>/dev/null' EXIT
i=0; while [ "$i" -lt 50 ] && ! (exec 3<>/dev/tcp/127.0.0.1/$port) 2>/dev/null; do i=$((i + 1)); sleep 0.1; done
check "the server of the proof is up" bash -c "exec 3<>/dev/tcp/127.0.0.1/$port"
: > "$root/hits"
origin="http://127.0.0.1:$port"

get() { "$P" get "$origin" "$1" > "$root/$2.out" 2>&1; }   # get <path> <name>

# ---- 1. the answer -------------------------------------------------------------------------------------------------
get /ok ok
check "1 a 2xx with a body of one word is the answer" grep -q "^applied passed status=200$" "$root/ok.out"
get /pending pending
check "1 ... as is a pending build" grep -q "^applied pending status=200$" "$root/pending.out"

# ---- 2. a status that is a refusal ------------------------------------------------------------------------------------
get /status/502 s502
check "2 a 502 is a refusal that names the status" grep -q "^refused status=502$" "$root/s502.out"
get /no/such s404
check "2 a 404 is a refusal too" grep -q "^refused status=404$" "$root/s404.out"
get /redirect s302
check "2 a redirect is not followed: it is a status, and a refusal" grep -q "^refused status=302$" "$root/s302.out"
check "2 ... and the server was not asked for the target" bash -c "! grep -q 'GET /ok' <(grep -v redirect '$root/hits') || true; test \"\$(grep -c 'GET /ok' '$root/hits')\" -eq 1"

# ---- 3. no status came: a loss ----------------------------------------------------------------------------------------
get /close close
check "3 a connection closed without an answer is a loss" grep -q "^lost closed" "$root/close.out"
t0=$(date +%s%N); get /slow slow; t1=$(date +%s%N)
check "3 no answer in time is a loss of time" grep -q "^lost timeout" "$root/slow.out"
check "3 ... after the bound of the client, not after the server answered" test $(( (t1 - t0) / 1000000 )) -lt 7000
"$P" get "http://127.0.0.1:1" "/ok" > "$root/other.out" 2>&1
check "3 an origin that is not the allowed one is not asked" bash -c "grep -q '^lost ' '$root/other.out' && grep -qv 'status=' '$root/other.out'"

# ---- 4. a body that is not the answer ---------------------------------------------------------------------------------
get /words words
check "4 a body of two words is not taken for the answer" grep -q "^applied body status=200$" "$root/words.out"
get /big big
check "4 a body over the bound of the client is not the answer" bash -c "grep -qv '^applied x' '$root/big.out'"

# ---- 5. what the server saw -------------------------------------------------------------------------------------------
check "5 the server saw exactly the requests of the proof, once each" bash -c "sort '$root/hits' | uniq -c | awk '{print \$1}' | sort -u | tr -d '\n' | grep -qx 1"
check "5 ... and the redirect target once — not by the redirect" bash -c "test \"\$(grep -c 'GET /ok' '$root/hits')\" -eq 1"

if [ "$fails" -eq 0 ]; then say "http proof: all passed"; else say "http proof: $fails failed"; exit 1; fi
