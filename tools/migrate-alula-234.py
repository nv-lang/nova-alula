"""Upgrade Alula 0.33 sources and trees to 0.34. Run on a clean copy with its libraries."""
import argparse
import json
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

previous = runpy.run_path(str(Path(__file__).with_name('migrate-alula-233.py')))
header = re.compile(r'^((?:- )?alula_version:[ \t]*)0\.33([ \t]*)$', re.M)
words = re.compile(r'\w+')
operators = {'не': '!', 'not': '!', 'и': '&&', 'and': '&&', 'или': '||', 'or': '||'}


def expression(line, table):
    """Scan code, including interpolations, leaving strings, comments and column names alone."""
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
            if (word in operators and not before.endswith(('сигнал(', 'signal(')) and not before.endswith('.') and after
                    and not after.startswith(('|', ':', ',', ')', ']', '}'))
                    and not (word == 'не' and after.startswith('убывает'))
                    and (word in ('не', 'not') or (before and not before.endswith('|')))):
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


def migrate_md(text):
    if not header.search(text):
        return text
    lines = header.sub(r'\g<1>0.34\2', text).split('\n')
    code = False
    signal_column = None
    for i, line in enumerate(lines):
        trimmed = line.lstrip()
        if trimmed.startswith('```'):
            code = not code
        elif code:
            lines[i] = expression(line, False)
        elif trimmed.startswith('|'):
            cells = re.split(r'(?<!\\)\|', line)
            if i == 0 or not lines[i - 1].lstrip().startswith('|'):
                signal_column = next((n for n, cell in enumerate(cells)
                                      if cell.strip() in ('сигналы', 'signals')), None)
            lines[i] = '|'.join(cell if n == signal_column else expression(cell, True)
                                for n, cell in enumerate(cells))
        elif line.startswith(('  - ', '\t- ')):
            lines[i] = expression(line, False)
        elif trimmed.startswith('- ') and ':' in line:
            key, value = line.split(':', 1)
            if key[2:].strip() not in ('File', 'Файл', 'Hash', 'Хеш', 'machine', 'library'):
                lines[i] = key + ':' + expression(value, False)
    return '\n'.join(lines)


def migrate(paths, cli=None, dry=False):
    inputs = {Path(p).resolve() for p in previous['candidates'](paths)}
    sources = {}
    trees = {}
    for p in sorted(inputs):
        if p.name.endswith('.alula.md') or p.name == 'registry.md':
            old = p.read_text(encoding='utf-8')
            if header.search(old):
                sources[p] = migrate_md(old)
        elif p.name.endswith('.alula.json'):
            tree = json.loads(p.read_text(encoding='utf-8'))
            if tree.get('alula_version') == '0.33' and tree.get('kind') == 'machine':
                trees[p] = tree
    pending = set()
    resolved = set()
    def resolve(p):
        if p in resolved:
            return
        if p in pending:
            raise ValueError(f'cyclic include: {p}')
        pending.add(p)
        lines = sources[p].split('\n')
        for line in lines:
            m = re.fullmatch(r'- (?:File|Файл): (\S+)\s*', line)
            if m:
                dep = (p.parent / m[1]).resolve()
                if dep in sources:
                    resolve(dep)
        previous['hashes'](lines, str(p), None, {str(k): v for k, v in sources.items()})
        sources[p] = '\n'.join(lines)
        pending.remove(p)
        resolved.add(p)
    for p in sources:
        resolve(p)
    pairs = {p: p.with_suffix('.md') for p in trees if p.with_suffix('.md').exists()}
    if not dry and pairs and not cli:
        raise ValueError('pass --alula to rebuild paired trees')
    if dry:
        return len(sources) + len(trees)
    # Stage inputs together, so failed compilation cannot leave partially upgraded files.
    import os
    import shutil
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
                    target.write_text(sources[p], encoding='utf-8')
                else:
                    shutil.copyfile(p, target)
        for p, tree in trees.items():
            target = stage(p)
            target.parent.mkdir(parents=True, exist_ok=True)
            if p in pairs:
                if pairs[p] not in inputs:
                    raise ValueError(f'include the paired Markdown source in the migration: {p}')
                subprocess.run([cli, 'compile', stage(pairs[p]), '-o', target], check=True)
                rebuilt = json.loads(target.read_bytes())
                if (rebuilt.get('alula_version') != '0.34' or
                        rebuilt.get('revision', 1) != tree.get('revision', 1)
                        or rebuilt.get('machine') != tree.get('machine')):
                    raise ValueError(f'unexpected machine, version or revision: {p}')
            else:
                if tree.get('includes'):
                    raise ValueError(f'rebuild tree with includes from source: {p}')
                tree['alula_version'] = '0.34'
                target.write_text(previous['dump_tree'](tree, p.read_text(encoding='utf-8')), encoding='utf-8')
        for p in [*sources, *trees]:
            p.write_bytes(stage(p).read_bytes())
    return len(sources) + len(trees)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='+')
    parser.add_argument('--alula')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    print('files:', migrate(args.paths, args.alula, args.dry_run))
