# Linux service-call store

[По-русски](linux-service-store.ru.md)

The trusted host starts an absolute Python executable with `-I -u` and the absolute
path to `tools/service_call_backend.py`. Keep both companion modules alongside it.
On Ubuntu install `python3-cryptography` for the system interpreter, or install
`cryptography` in the selected virtual environment. Check the actual interpreter
with `/usr/bin/python3 -I -c 'from cryptography.hazmat.primitives.ciphers.aead import AESGCM'`.

## Provision once

Use separate private directories for keys and data, owned by the service account.
Keep their parent paths under deployment control. Run as the service account.
This example creates a new key exclusively and fails if it already exists.

```sh
umask 077
mkdir -p "$HOME/.alula/keys" "$HOME/.alula/data"
python3 - "$HOME/.alula/keys/service.key" <<'PY'
import os, sys
with open(sys.argv[1], 'xb') as f:
    f.write(os.urandom(32))
    f.flush()
    os.fsync(f.fileno())
PY
```

Use one independent 32-byte random binary key per ledger. The key must be
a regular file owned by the effective user with mode 0400 or 0600, one link,
and no final symlink. Keep a protected backup separate from the ledger.
Never regenerate the key on restart. There is no automatic rotation or recovery
from a lost key. A process with access to the key and journal can read private data.

## Open

Add this member to the existing version 2 `open` JSON object in
`StoreProcessConfig.initialization`. Substitute the actual absolute key path.
Set the existing `path` field to the absolute ledger path in the data directory.
Keep the existing grants, clock and retention fields. Only the trusted host
constructs this frame. Never send key bytes in frames, command arguments or logs.

```json
{"protection":{"provider":"linux-aesgcm","key_path":"/home/service/.alula/keys/service.key"}}
```

Windows uses `{"protection":{"provider":"windows-dpapi"}}`. Only Windows also
accepts the original v2 frame without this field, selecting user DPAPI.
A missing Linux provider, missing dependency, invalid key or failed journal
authentication returns `backend_open_failed`. Stop and check provisioning.
Do not reset the ledger. There is no plaintext mode.

Linux uses HKDF-SHA256 with the domain `alula-service-call/2/linux-aesgcm/v1`
to derive separate keys for AES-256-GCM and HMAC-SHA256. Private payloads use
a fresh 12-byte random nonce, the store's associated data and a 16-byte tag.
Administrative metadata remains visible. The 32-byte trailer authenticates
each complete frame including its header, also after compaction. Windows keeps
its existing SHA-256 trailer. Ledgers are provider-specific.
The existing torn-tail recovery discards incomplete final writes. Frame
authentication cannot prevent deletion, truncation or rollback to an older
valid ledger. Protect the directory and backups accordingly.

## Run the focused tests

Load the Nova environment and run from the repository root using a fresh
temporary directory. These tests use disposable keys and local child processes.

```sh
set -eu
umask 077
export ALULA_STORE_TEST_DIRECTORY="$(mktemp -d)"
export ALULA_STORE_TEST_PYTHON=/usr/bin/python3
export ALULA_STORE_TEST_BACKEND="$PWD/tools/service_call_backend.py"
export ALULA_STORE_TEST_KEY_PATH="$ALULA_STORE_TEST_DIRECTORY/key"
head -c 32 /dev/urandom > "$ALULA_STORE_TEST_KEY_PATH"
export ALULA_STORE_TEST_PROBE="$ALULA_STORE_TEST_DIRECTORY/probe"
(cd probes/service_bridge_probe && nova build main.nv -o "$ALULA_STORE_TEST_PROBE")
nova test src/service_calls --jobs 2 --timeout 600
(cd tools && "$ALULA_STORE_TEST_PYTHON" -m unittest test_service_call_store)
```
