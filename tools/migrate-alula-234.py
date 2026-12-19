"""Upgrade Alula 0.33 sources and trees to 0.34. Run on a clean copy with its libraries.

Only code takes operators: code blocks, action lists, the lines `- Инвариант:`/`- Кроме:` and the
columns `Condition`/`Условие`, `when`/`когда`, `expression`/`выражение`, `Actions` и `Действия`; the words `не`/`not`, `и`/`and`, `или`/`or` become `!`, `&&`, `||`.
`registry.md` gets only the header. Prose, names, descriptions, titles and signals stay as written.
A tree keeps its bytes except `alula_version` and the hashes of the includes; a paired tree is
rebuilt with `alula compile` and the whole rebuilt tree must equal the original with those changes,
or nothing of the set is written.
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

previous = runpy.run_path(str(Path(__file__).with_name('migrate-alula-233.py')))
header = re.compile(r'^((?:- )?alula_version:[ \t]*)0\.33([ \t]*)$', re.M)
tree_version = re.compile(r'("alula_version"\s*:\s*)"0\.33"')
words = re.compile(r'\w+')
operators = {'не': '!', 'not': '!', 'и': '&&', 'and': '&&', 'или': '||', 'or': '||'}
condition_columns = ('condition', 'условие', 'when', 'когда', 'expression', 'выражение', 'actions', 'действия')
expression_keys = ('Инвариант', 'Invariant', 'Кроме', 'Except')
file_line = re.compile(r'^- (?:File|Файл): (\S+)\s*$')
hash_line = re.compile(r'^- (Хеш|Hash): ([0-9a-f]{12})\s*$')
fence = re.compile(r'(`{3,}|~{3,})')


def expression(line, table):
    """Scan code, including interpolations, leaving strings and comments alone."""
    out = []
    stack = []
    i = 0
    while i < len(line):
        c = line[i]
        if stack and stack[-1] == '"':
            if c == '\\':
                out.append(line[i:i+2])
                i += 2
                continue
            if c == '"':
                stack.pop()
            elif line.startswith('$' + '{', i):
                stack.append('}')
                out.append('$' + '{')
                i += 2
                continue
        elif c == '"':
            stack.append('"')
        elif c == '{':
            stack.append('}')
        elif c == '}' and stack:
            stack.pop()
        elif line.startswith('//', i) and not table:
            out.append(line[i:])
            break
        elif match := words.match(line, i):
            word = match[0]
            before, after = line[:i].rstrip(), line[match.end():].lstrip()
            if (word in operators and not before.endswith(('сигнал(', 'signal(')) and not before.endswith('.') and (after or (not table and before))
                    and not after.startswith(('|', ':', ',', ')', ']', '}'))
                    and not (word == 'не' and after.startswith('убывает'))
                    and (word in ('не', 'not') or before or table)):
                word = operators[word]
                if table and word == '||':
                    word = r'\|\|'
            out.append(word)
            i = match.end()
            if word == "!":
                while i < len(line) and line[i] in " \t":
                    i += 1
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def migrate_md(text, registry=False):
    if not header.search(text):
        return text
    lines = header.sub(r'\g<1>0.34\2', text).split('\n')
    if registry:
        return '\n'.join(lines)
    code = None
    columns = ()
    for i, line in enumerate(lines):
        trimmed = line.lstrip()
        if match := fence.match(trimmed):
            if code and match[1][0] == code[0] and len(match[1]) >= len(code):
                code = None
            elif not code:
                code = match[1]
        elif code:
            lines[i] = expression(line, False)
        elif trimmed.startswith('|'):
            cells = re.split(r'(?<!\\)\|', line)
            if i == 0 or not lines[i - 1].lstrip().startswith('|'):
                columns = tuple(n for n, cell in enumerate(cells) if n and cell.strip().lower() in condition_columns)
            lines[i] = '|'.join(expression(cell, True) if n in columns else cell for n, cell in enumerate(cells))
        elif re.match(r'( {2,}|\t)- ', line):
            lines[i] = expression(line, False)
        elif match := re.match(r'- ([^:]+):(.*)$', line):
            if match[1] in expression_keys:
                lines[i] = f'- {match[1]}:' + expression(match[2], False)
    return '\n'.join(lines)


def decode(raw):
    """Text without CR, and whether its lines end with CRLF."""
    text = raw.decode('utf-8')
    return text.replace('\r\n', '\n'), '\r\n' in text


def encode(text, crlf):
    return (text.replace('\n', '\r\n') if crlf else text).encode('utf-8')


def tree_text(tree, text, hashes, p):
    """The tree with `alula_version` 0.34 and the hashes of its includes, keeping every other byte."""
    new, count = tree_version.subn(r'\g<1>"0.34"', text)
    for old, fresh in hashes.items():
        new, n = re.subn(r'("hash"\s*:\s*")' + old + '(")', r'\g<1>' + fresh + r'\2', new)
        count += n
    expected = dict(tree, alula_version='0.34')
    if 'includes' in tree:
        expected['includes'] = [dict(inc, hash=hashes.get(inc['hash'], inc['hash'])) for inc in tree['includes']]
    if not count or json.loads(new) != expected:
        raise ValueError(f'cannot change alula_version and library hashes alone: {p}')
    return new, expected


def difference(rebuilt, original):
    names = [k for k in sorted(rebuilt.keys() | original.keys()) if rebuilt.get(k) != original.get(k)]
    return ', '.join(names)


def migrate(paths, cli=None, dry=False):
    inputs = {Path(p).resolve() for p in previous['candidates'](paths)}
    sources = {}
    trees = {}
    for p in sorted(inputs):
        if p.name.endswith('.alula.md') or p.name == 'registry.md':
            text, crlf = decode(p.read_bytes())
            if header.search(text):
                sources[p] = [migrate_md(text, p.name == 'registry.md'), crlf]
        elif p.name.endswith('.alula.json'):
            tree = json.loads(p.read_bytes())
            if tree.get('alula_version') == '0.33' and tree.get('kind') == 'machine':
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
            if previous['lib_hash'](disk) != mh[2]:
                raise ValueError(f'{place}: library hash does not match {lib}: {mh[2]} declared, '
                                 f'{previous["lib_hash"](disk)} computed')
            if lib not in sources:
                if header.search(disk):
                    raise ValueError(f'{place}: library of 0.33 outside the migration, include it: {lib}')
                continue
            resolve(lib)
            lines[i + 1] = f'- {mh[1]}: {previous["lib_hash"](sources[lib][0])}'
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
    # Stage inputs together, so failed compilation cannot leave partially upgraded files.
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        common = Path(os.path.commonpath([p.parent for p in inputs])) if inputs else base

        def stage(p):
            return base / p.relative_to(common)
        for p in inputs:
            if p in sources or p.name.endswith('.alula.md') or p.name in ('registry.md', 'journal.md'):
                target = stage(p)
                target.parent.mkdir(parents=True, exist_ok=True)
                if p in sources:
                    target.write_bytes(encode(*sources[p]))
                else:
                    shutil.copyfile(p, target)
        for p, (tree, text, crlf) in trees.items():
            target = stage(p)
            target.parent.mkdir(parents=True, exist_ok=True)
            if tree.get('includes'):
                if p not in pairs:
                    raise ValueError(f'rebuild tree with includes from source: {p}')
                if pairs[p] not in inputs:
                    raise ValueError(f'include the paired Markdown source in the migration: {p}')
            hashes = {}
            for inc in tree.get('includes', []):
                lib = (p.parent / inc['file']).resolve()
                if lib.is_file():
                    hashes[inc['hash']] = previous['lib_hash'](sources[lib][0] if lib in sources else read(lib))
            new, expected = tree_text(tree, text, hashes, p)
            if p in pairs:
                subprocess.run([cli, 'compile', stage(pairs[p]), '-o', target], check=True)
                rebuilt = json.loads(target.read_bytes())
                # A newer compiler writes its own header. Keep the migration target at 0.34.
                if rebuilt.get('alula_version') == '0.35' and expected.get('alula_version') == '0.34':
                    rebuilt['alula_version'] = '0.34'
                if rebuilt != expected:
                    raise ValueError(f'rebuilt tree differs from the original beyond alula_version and library '
                                     f'hashes: {p}: {difference(rebuilt, expected)}')
            target.write_bytes(encode(new, crlf))
        for p in [*sources, *trees]:
            p.write_bytes(stage(p).read_bytes())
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
