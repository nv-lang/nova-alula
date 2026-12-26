"""An exact argv grant never implicitly authorizes a different lifetime."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve()
here = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    marker = root / 'started'
    request = dict(program=Path(sys.executable).as_posix(), folder=root.as_posix(),
                   argv=['-I', '-c', "open('started','xb').close()"], stdin='')
    (root / 'input.json').write_text(json.dumps(request), encoding='utf-8')
    for lifetime, queued in [(None, True), (None, False), ('managed', False),
                             ('managed', True), ('foreground', True), ('other', False),
                             ('foreground', False)]:
        grant = dict(request)
        if lifetime is not None:
            grant['lifetime'] = lifetime
        raw = json.dumps(grant).encode()
        (root / 'grant.json').write_bytes(raw)
        config = (f'authority = "{root.as_posix()}"\n'
                  f'grant_sha256 = "{hashlib.sha256(raw).hexdigest()}"\n'
                  'timeout_ms = 5000\nstdout_limit = 512\nstderr_limit = 512\n')
        if queued:
            config += 'queue_ms = 2500\nstop_ms = 500\n'
        (root / 'config').write_text(config, encoding='utf-8')
        p = subprocess.run([cli, 'start', here / 'process.alula.md', '--registry',
                            here / 'registry.md', '--config', 'config', '--input', 'input.json'],
                           cwd=root, capture_output=True, timeout=12)
        allowed = lifetime == 'foreground' and not queued
        if marker.exists() != allowed or p.returncode != (0 if allowed else 1):
            raise RuntimeError((lifetime, queued, marker.exists(), p.returncode, p.stdout, p.stderr))
        print('PASS RunIt', lifetime, 'queued', queued, 'started', allowed)
