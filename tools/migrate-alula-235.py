"""Migrate Alula 0.34 and preview 0.35 to 0.35 on a clean copy including libraries.
Use --alula with the new compiler to check paired trees before writing.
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
header = re.compile(r'^((?:- )?alula_version:[ \t]*)0\.3[45]([ \t]*)$', re.M)
tree_version = re.compile(r'("alula_version"\s*:\s*)"0\.3[45]"')
condition_columns = ('condition', 'условие', 'when', 'когда', 'expression', 'выражение', 'actions', 'действия')
expression_keys = ('Инвариант', 'Invariant', 'Кроме', 'Except', 'Набор', 'Set',
                   'Срок тишины', 'Idle term', 'Предел запросов', 'Request limit',
                   'При входе', 'On entry', 'При приёме', 'On accept')
file_line = re.compile(r'^- (?:File|Файл): (\S+)\s*$')
hash_line = re.compile(r'^- (Хеш|Hash): ([0-9a-f]{12})\s*$')
fence = re.compile(r'(`{3,}|~{3,})')


methods = set('filter map any all count first_where фильтр отобразить любой все количество первый_где'.split())
condition_columns += ('response', 'ответ', 'value', 'значение', 'initial', 'начальное',
                      'default', 'по умолчанию')
token = re.compile(r'//[^\n]*|\w+|\\?\||[^\s]')


def expression(text):
    """Rewrite tokens, descending into interpolations but preserving literal text."""
    changes = []

    def scan(start, interpolation=False):
        words, stack = [], []
        i = start
        while i < len(text):
            m = token.search(text, i)
            if not m:
                break
            w = m[0]
            i = m.end()
            if w.startswith('//'):
                continue
            if w == '"':
                while i < len(text):
                    if text[i] == '\\':
                        i += 2
                    elif text.startswith('${', i):
                        i = scan(i + 2, True)
                    elif text[i] == '"':
                        i += 1
                        break
                    else:
                        i += 1
            if w == '}' and interpolation and not stack:
                return i
            if w in ('(', '{', '['):
                method = (w == '(' and len(words) >= 2 and words[-2][0] == '.'
                          and words[-1][0] in methods)
                stack.append((m, method, len(words)))
            elif w in (')', '}', ']') and stack:
                opening, method, j = stack.pop()
                if method and w == ')' and len(words) > j + 1 and words[j+1][0] in ('|', r'\|'):
                    changes.extend([(opening.start(), opening.end(), '{'), (m.start(), i, '}')])
            if w == '{' and words and words[-1][0] in ('then', 'то'):
                prev = words[-1]
                if any(t[0] in ('if', 'если') for t in words[:-1]) and words[-2][0] not in ('if', 'если', '.'):
                    end = prev.end()
                    while end < len(text) and text[end] in ' \t':
                        end += 1
                    changes.append((prev.start(), end, ''))
            words.append(m)
        return len(text)

    scan(0)
    for a, b, value in sorted(changes, reverse=True):
        text = text[:a] + value + text[b:]
    return text


def migrate_md(text, registry=False):
    if not header.search(text):
        return text
    lines = header.sub(r'\g<1>0.35\2', text, count=1).split('\n')
    section = ''
    code = None
    columns = ()
    for i, line in enumerate(lines):
        trimmed = line.lstrip()
        if match := fence.match(trimmed):
            if code and match[1][0] == code[0] and len(match[1]) >= len(code):
                if section:
                    for j in range(begin, i):
                        lines[j] = re.sub(r'^([ \t]*)' + section, r'\1', lines[j])
                if not registry:
                    lines[begin:i] = expression('\n'.join(lines[begin:i])).split('\n') if i > begin else []
                code = None
            elif not code:
                begin = i + 1
                code = match[1]
        elif code:
            continue
        elif trimmed.startswith('#'):
            section = ''
            if re.fullmatch(r'##\s+(?:Типы|Types)(?:\s*:.*)?\s*', trimmed):
                section = r'(?:тип|type)[ \t]+(?=\w+[ \t]*(?:\{|enum\b|перечисление\b))'
            elif not registry and re.fullmatch(r'##\s+(?:Функции|Functions)\s*', trimmed):
                section = r'(?:функция|fn)[ \t]+(?=\w+[ \t]*\()'
        elif registry:
            continue
        elif trimmed.startswith('|'):
            cells = re.split(r'(?<!\\)\|', line)
            if i == 0 or not lines[i - 1].lstrip().startswith('|'):
                columns = tuple(n for n, cell in enumerate(cells) if n and cell.strip().lower() in condition_columns)
            lines[i] = '|'.join(expression(cell) if n in columns else cell for n, cell in enumerate(cells))
        elif re.match(r'( {2,}|\t)- ', line):
            lines[i] = expression(line)
        elif match := re.match(r'- ([^:]+):(.*)$', line):
            if match[1] in expression_keys:
                lines[i] = f'- {match[1]}:' + expression(match[2])
    return '\n'.join(lines)


def decode(raw):
    """Text without CR, and whether its lines end with CRLF."""
    text = raw.decode('utf-8')
    return text.replace('\r\n', '\n'), '\r\n' in text


def encode(text, crlf):
    return (text.replace('\n', '\r\n') if crlf else text).encode('utf-8')


def tree_text(tree, text, hashes, p):
    """The tree with `alula_version` 0.35 and the hashes of its includes, keeping every other byte."""
    new, count = tree_version.subn(r'\g<1>"0.35"', text)
    for old, fresh in hashes.items():
        new, n = re.subn(r'("hash"\s*:\s*")' + old + '(")', r'\g<1>' + fresh + r'\2', new)
        count += n
    expected = dict(tree, alula_version='0.35')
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
            if tree.get('kind') == 'machine' and (tree.get('alula_version') == '0.34' or
                    (tree.get('alula_version') == '0.35' and p.with_suffix('.md').exists())):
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
                if migrate_md(disk) != disk:
                    raise ValueError(f'{place}: library of 0.34 outside the migration, include it: {lib}')
                continue
            resolve(lib)
            lines[i + 1] = f'- {mh[1]}: {previous["lib_hash"](sources[lib][0])}'
        sources[p][0] = '\n'.join(lines)
        pending.remove(p)
        resolved.add(p)
    for p in sources:
        resolve(p)
    changed = {p for p in sources if sources[p][0] != read(p)}
    trees = {p: v for p, v in trees.items()
             if v[0]['alula_version'] == '0.34' or p.with_suffix('.md') in changed
             or any((p.parent / inc['file']).resolve() in changed for inc in v[0].get('includes', []))}
    pairs = {p: p.with_suffix('.md') for p in trees if p.with_suffix('.md').exists()}
    if pairs and not cli:
        raise ValueError('pass --alula to rebuild paired trees')
    if not changed and not trees:
        return 0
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
            if p in pairs and pairs[p] not in inputs:
                raise ValueError(f'include the paired Markdown source in the migration: {p}')
            target = stage(p)
            target.parent.mkdir(parents=True, exist_ok=True)
            if tree.get('includes'):
                if p not in pairs:
                    raise ValueError(f'rebuild tree with includes from source: {p}')
            hashes = {}
            for inc in tree.get('includes', []):
                lib = (p.parent / inc['file']).resolve()
                if lib.is_file():
                    hashes[inc['hash']] = previous['lib_hash'](sources[lib][0] if lib in sources else read(lib))
            new, expected = tree_text(tree, text, hashes, p)
            if p in pairs:
                subprocess.run([cli, 'compile', stage(pairs[p]), '-o', target], check=True)
                rebuilt = json.loads(target.read_bytes())
                if rebuilt != expected:
                    raise ValueError(f'rebuilt tree differs from the original beyond alula_version and library '
                                     f'hashes: {p}: {difference(rebuilt, expected)}')
            target.write_bytes(encode(new, crlf))
        if dry:
            return len(changed) + len(trees)
        for p in [*changed, *trees]:
            p.write_bytes(stage(p).read_bytes())
    return len(changed) + len(trees)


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
