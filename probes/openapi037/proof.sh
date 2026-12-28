#!/usr/bin/env bash
set -euo pipefail

nova_command=(nova-heavy-slot --targeted nova)
if [[ ${1:-} == --inside-nova-slot ]]; then
    nova_command=(nova)
    shift
fi

probe=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$probe/../.." && pwd)
sdk=${1:-"$repo"}
sdk=$(cd "$sdk" && pwd)
if [[ ! -f "$sdk/src/service_adapters/dispatch.nv" ]]; then
    echo "Pass the Alula checkout containing src/service_adapters as the first argument." >&2
    exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# Compile the real SDK in a scratch package with no remote dependencies.
cp -R "$sdk/src" "$work/src"
cp -R "$sdk/tools" "$work/tools"
mkdir -p "$work/src/openapi_client" "$work/src/openapi_probe"
cat > "$work/nova.toml" <<'TOML'
[package]
name = "alula"
version = "0.37.0"

[lib]
src = "src"
TOML
generator="$repo/tools/openapi037.py"
python3 -B "$probe/test_generator.py"
generate() {
    python3 "$generator" "$1" --dependency models.json --module alula.openapi_client -o "$2"
}
client="$work/src/openapi_client/client.nv"
generate "$probe/gitlab.json" "$client"
generate "$probe/gitlab.json" "$work/repeat.nv"
cmp "$client" "$work/repeat.nv"
cp "$probe/main.nv" "$work/src/openapi_probe/main.nv"
cd "$work"
"${nova_command[@]}" build src/openapi_probe/main.nv --strict-effects --toolchain clang --timeout 600 -o "$work/probe"
"$work/probe"
echo "PASS compiled Nova client and manual adapter comparison"

# Change the pinned wire type and regenerate against the same adapter source.
cp "$probe/models.json" "$work/models.json"
python3 - "$probe/gitlab.json" "$work/incompatible.json" <<'PY'
import json
from pathlib import Path
import sys

source, output = map(Path, sys.argv[1:])
document = json.loads(source.read_bytes())
field = document["components"]["schemas"]["NewIssue"]["properties"]["confidential"]
field["type"] = "string"
output.write_text(json.dumps(document), encoding="utf-8")
PY
generate "$work/incompatible.json" "$client"
if "${nova_command[@]}" build src/openapi_probe/main.nv --strict-effects --toolchain clang --timeout 600 \
    -o "$work/incompatible" >"$work/incompatible.log" 2>&1; then
    echo "Expected the adapter build to fail after changing confidential from bool to str." >&2
    exit 1
fi
if ! grep -Eq 'error:.*field_confidential.*declared as .str.*type .bool' "$work/incompatible.log"; then
    cat "$work/incompatible.log" >&2
    exit 1
fi
echo "PASS incompatible OpenAPI schema rejected by Nova"
