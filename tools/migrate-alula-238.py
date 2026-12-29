"""Move 0.37 machines, libraries, registries, and compiled machines to 0.38.

Pass all dependent machines and libraries in one invocation. The migration
updates the version and the hashes of included libraries. Use --dry-run to
validate and list the changes without writing files.
"""
import argparse
import json
from pathlib import Path
import re
import runpy
import sys

previous = runpy.run_path(str(Path(__file__).with_name('migrate-alula-233.py')))
candidates = previous['candidates']
lib_hash = previous['lib_hash']
HEADER = re.compile(r'^((?:- )?alula_version:[ \t]*)0\.37(?=[ \t]*\r?$)', re.M)
FENCE = re.compile(r'^ {0,3}(\x60{3,}|~{3,})')
FILE = re.compile(r'^- (?:File|Файл):[ \t]+(\S+)[ \t]*$')
HASH = re.compile(r'^(- (?:Hash|Хеш):[ \t]+)([0-9a-f]{12})([ \t]*)$')


def migrate_header(text):
    """Raise the version in the document header and preserve line endings."""
    end = re.search(r'^##[ \t]|^ {0,3}(?:\x60{3,}|~{3,})', text, re.M)
    boundary = end.start() if end else len(text)
    header, count = HEADER.subn(r'\g<1>0.38', text[:boundary])
    if count > 1:
        raise ValueError('duplicate 0.37 version headers')
    return header + text[boundary:]


def migrate(paths, dry=False):
    inputs = sorted({Path(p).resolve() for p in candidates(paths)})
    originals = {}
    changed = {}
    pending = set()

    def read(path):
        if path not in originals:
            originals[path] = path.read_bytes().decode('utf-8')
        return originals[path]

    def updated_hash(path, name, declared):
        library = (path.parent / name).resolve()
        source = read(library)
        actual = lib_hash(source)
        if actual != declared:
            raise ValueError(f'{path}: {library}: library hash is {actual}, expected {declared}')
        if library not in inputs:
            if migrate_header(source) != source:
                raise ValueError(f'{path}: include the library in the migration: {library}')
            return actual
        return lib_hash(update_source(library))

    def update_source(path):
        if path in changed:
            return changed[path]
        if path in pending:
            raise ValueError(f'cyclic library include: {path}')
        pending.add(path)
        source = read(path)
        lines = migrate_header(source).splitlines(keepends=True)
        in_includes = False
        fence = ''
        name = None
        for index, line in enumerate(lines):
            body = line.rstrip('\r\n')
            marker = FENCE.match(body)
            if marker:
                token = marker[1]
                if not fence:
                    fence = token
                elif token.startswith(fence) and not body[marker.end():].strip():
                    fence = ''
                continue
            if fence:
                continue
            if body.startswith('## '):
                in_includes = body.rstrip() in ('## Includes', '## Подключения')
                name = None
            if not in_includes:
                continue
            if body.startswith('### '):
                name = None
            file = FILE.fullmatch(body)
            if file:
                name = file[1]
            digest = HASH.fullmatch(body)
            if name and digest:
                fresh = updated_hash(path, name, digest[2])
                lines[index] = digest[1] + fresh + digest[3] + line[len(body):]
        pending.remove(path)
        changed[path] = ''.join(lines)
        return changed[path]

    for path in inputs:
        if path.name.endswith('.alula.md') or path.name == 'registry.md':
            update_source(path)
        elif path.name.endswith('.alula.json'):
            text = read(path)
            tree = json.loads(text)
            if tree.get('kind') != 'machine' or tree.get('alula_version') not in ('0.37', '0.38'):
                continue
            expected = dict(tree, alula_version='0.38')
            digest_updates = {}
            if 'includes' in tree:
                expected['includes'] = []
                for item in tree['includes']:
                    fresh = updated_hash(path, item['file'], item['hash'])
                    digest_updates[item['hash']] = fresh
                    expected['includes'].append(dict(item, hash=fresh))
            new = re.sub(r'("alula_version"\s*:\s*)"0\.37"', r'\g<1>"0.38"', text)
            new = re.sub(r'("hash"\s*:\s*")([0-9a-f]{12})(")',
                         lambda m: m[1] + digest_updates.get(m[2], m[2]) + m[3], new)
            if json.loads(new) != expected:
                raise ValueError(f'{path}: cannot update the root version and include hashes safely')
            changed[path] = new

    edits = [path for path, text in changed.items() if text != originals[path]]
    for path in sorted(edits):
        if not dry:
            path.write_bytes(changed[path].encode('utf-8'))
    return sorted(edits)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='+')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        edits = migrate(args.paths, args.dry_run)
    except (ValueError, OSError, TypeError, KeyError) as error:
        sys.exit(f'{Path(sys.argv[0]).name}: {error}')
    for path in edits:
        print(path)
    print(f'files: {len(edits)}')
