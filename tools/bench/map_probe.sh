#!/bin/sh
# map_probe.sh - the reproductions for Nova of `tools/bench/map_hash.nv` (HashMap) and `map_index.nv` (IndexMap): each is built in a
# project of its own (`nova.toml` of this repository, the file as `src/main.nv`), and the verdict is printed: the errors of the
# compiler, or `built` when the toolchain takes a map keyed by a type of the product. Usage: sh tools/bench/map_probe.sh [nova]
set -u
here=$(cd "$(dirname "$0")" && pwd)
nova=${1:-nova}
rc=0
for name in map_hash map_index; do
    tmp=$(mktemp -d) || exit 2
    mkdir -p "$tmp/src"
    cp "$here/../../nova.toml" "$tmp/nova.toml"
    cp "$here/$name.nv" "$tmp/src/main.nv"
    out=$("$nova" build "$tmp/src/main.nv" -o "$tmp/probe" 2>&1)
    if [ $? -eq 0 ] && [ -x "$tmp/probe" ]; then
        echo "$name: built and runs: $("$tmp/probe" 2>&1 | head -n 1)"
    else
        echo "$name: does not compile"
        printf '%s\n' "$out" | grep -oE "error: [^;]{0,160}" | sort -u | head -n 4 | sed 's/^/    /'
        rc=1
    fi
    rm -rf "$tmp"
done
exit $rc
