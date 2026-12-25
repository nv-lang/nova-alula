"""Migrate Alula 0.35 to 0.36 on a clean copy including libraries.

The language changes in two points: a file of 0.36 reads `input.<field>` in the rows of its
machine (specification, section 1), and it reads a field only, never the whole record of the
input. A file of 0.35 that reads the whole record where the input may be read (for example an
initial value `if input == input { input.count } else { 0 }`) does not pass the check of 0.36:
with --alula the migration compiles every source in its new form before writing anything and
stops on such a read. Otherwise a source needs no other edit, so the migration raises the
version in the headers and in the trees and recomputes the hashes of the includes (the hash
covers the header of the library). A datum copied from the input stays: the journal
and the libraries may depend on it. Use --alula with the compiler of 0.36 to check paired
trees before writing.
"""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile

base233 = runpy.run_path(str(Path(__file__).with_name('migrate-alula-233.py')))
base234 = runpy.run_path(str(Path(__file__).with_name('migrate-alula-234.py')))
header = re.compile(r'^((?:- )?alula_version:[ \t]*)0\.35([ \t]*)$', re.M)
tree_version = re.compile(r'("alula_version"\s*:\s*)"0\.35"')
file_line = re.compile(r'^- (?:File|Файл): (\S+)\s*$')
hash_line = re.compile(r'^- (Хеш|Hash): ([0-9a-f]{12})\s*$')
lib_hash = base233['lib_hash']
candidates = base233['candidates']
decode = base234['decode']
encode = base234['encode']
difference = base234['difference']


def tree_text(tree, text, hashes, p):
    """The tree with `alula_version` 0.36 and the hashes of its includes, keeping every other byte."""
    new, count = tree_version.subn(r'\g<1>"0.36"', text)
    for old, fresh in hashes.items():
        new, n = re.subn(r'("hash"\s*:\s*")' + old + '(")', r'\g<1>' + fresh + r'\2', new)
        count += n
    expected = dict(tree, alula_version='0.36')
    if 'includes' in tree:
        expected['includes'] = [dict(inc, hash=hashes.get(inc['hash'], inc['hash'])) for inc in tree['includes']]
    if not count or json.loads(new) != expected:
        raise ValueError(f'cannot change alula_version and library hashes alone: {p}')
    return new, expected


def migrate(paths, cli=None, dry=False):
    inputs = {Path(p).resolve() for p in candidates(paths)}
    sources = {}
    trees = {}
    for p in sorted(inputs):
        if p.name.endswith('.alula.md') or p.name == 'registry.md':
            text, crlf = decode(p.read_bytes())
            if header.search(text):
                sources[p] = [header.sub(r'\g<1>0.36\2', text), crlf]
        elif p.name.endswith('.alula.json'):
            tree = json.loads(p.read_bytes())
            if tree.get('alula_version') == '0.35' and tree.get('kind') == 'machine':
                trees[p] = (tree, *decode(p.read_bytes()))
    pending = set()
    resolved = set()

    def read(p):
        return decode(p.read_bytes())[0]

    def resolve(p):
        if p in resolved:
            return
        if p in pending:
            raise ValueError(f'cyclic include: {p}')
        pending.add(p)
        lines = sources[p][0].split('\n')
        for i, line in enumerate(lines):
            m = file_line.match(line)
            if not m or i + 1 >= len(lines):
                continue
            mh = hash_line.match(lines[i + 1])
            if not mh:
                continue
            lib = (p.parent / m[1]).resolve()
            place = f'{p}:{i + 2}'
            if not lib.is_file():
                raise ValueError(f'{place}: library not found: {lib}')
            disk = read(lib)
            if lib_hash(disk) != mh[2]:
                raise ValueError(f'{place}: library hash does not match {lib}: {mh[2]} declared, '
                                 f'{lib_hash(disk)} computed')
            if lib not in sources:
                if header.search(disk):
                    raise ValueError(f'{place}: library of 0.35 outside the migration, include it: {lib}')
                continue
            resolve(lib)
            lines[i + 1] = f'- {mh[1]}: {lib_hash(sources[lib][0])}'
        sources[p][0] = '\n'.join(lines)
        pending.remove(p)
        resolved.add(p)
    for p in sources:
        resolve(p)
    pairs = {p: p.with_suffix('.md') for p in trees if p.with_suffix('.md').exists()}
    if pairs and not cli:
        raise ValueError('pass --alula to rebuild paired trees')
    if dry:
        return len(sources) + len(trees)
    # Stage inputs together, so a failed compilation cannot leave partially moved files.
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        common = Path(os.path.commonpath([p.parent for p in inputs])) if inputs else base

        def stage(p):
            return base / p.relative_to(common)
        moved = {}
        for p in inputs:
            if p in sources or p.name.endswith('.alula.md') or p.name in ('registry.md', 'journal.md'):
                target = stage(p)
                target.parent.mkdir(parents=True, exist_ok=True)
                if p in sources:
                    target.write_bytes(encode(*sources[p]))
                else:
                    shutil.copyfile(p, target)
        for p, (tree, text, crlf) in trees.items():
            hashes = {}
            if p in pairs:
                for inc in tree.get('includes', []):
                    lib = (p.parent / inc['file']).resolve()
                    hashes[inc['hash']] = lib_hash(sources[lib][0] if lib in sources else read(lib))
            new, expected = tree_text(tree, text, hashes, p)
            moved[p] = (new, expected, crlf)
            target = stage(p)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(encode(new, crlf))
        # A source of 0.35 may read the whole record where the input is read; the rule of 0.36 refuses it. The sources are
        # compiled in their staged form with the compiler of 0.36 before anything is written, and such a read stops the migration.
        if cli:
            for p in sorted(sources):
                if not p.name.endswith('.alula.md'):
                    continue
                built = subprocess.run([cli, 'compile', str(stage(p)), '-o', str(stage(p).with_suffix('.built.json'))],
                                       capture_output=True, text=True, encoding='utf-8', errors='replace')
                # the compiler names the issues of a file and may exit with 0: the diagnosis is read from its output
                if 'input is read as a whole' in built.stdout + built.stderr:
                    raise ValueError(f'{p}: the file reads the whole record of the input, which a file of 0.36 refuses; '
                                     f'name the field (input.<field>) before the migration')
        for p in pairs:
            new, expected, crlf = moved[p]
            target = stage(p)
            rebuilt_path = target.with_suffix('.rebuilt.json')
            subprocess.run([cli, 'compile', str(stage(pairs[p])), '-o', str(rebuilt_path)], check=True)
            rebuilt = json.loads(rebuilt_path.read_bytes())
            if rebuilt != expected:
                raise ValueError(f'rebuilt tree differs from the original beyond alula_version and library '
                                 f'hashes: {p}: {difference(rebuilt, expected)}')
        for p in moved:
            p.write_bytes(encode(moved[p][0], moved[p][2]))
        for p in sources:
            p.write_bytes(encode(*sources[p]))
    return len(sources) + len(trees)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='+')
    parser.add_argument('--alula')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        print('files:', migrate(args.paths, args.alula, args.dry_run))
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(f'{Path(sys.argv[0]).name}: {e}')
