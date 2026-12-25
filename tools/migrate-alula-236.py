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
header_of = re.compile(r'^-\s+(machine|library)\s*:[ \t]*(\S*)', re.M)
file_line = re.compile(r'^- (?:File|Файл): (\S+)\s*$')
tree_version = re.compile(r'("alula_version"\s*:\s*)"0\.35"')
hash_line = re.compile(r'^- (Хеш|Hash): ([0-9a-f]{12})\s*$')
lib_hash = base233['lib_hash']
candidates = base233['candidates']
decode = base234['decode']
encode = base234['encode']
difference = base234['difference']


def lower_appends(node):
    """The tree of 0.35 with every joining of one element (`add` of a list of one item) as the action `push` of 0.36."""
    if isinstance(node, dict):
        value = node.get('value')
        if (node.get('do') == 'add' and isinstance(value, dict) and set(value) == {'op', 'items'}
                and value.get('op') == 'list' and isinstance(value.get('items'), list) and len(value['items']) == 1):
            return {'do': 'push', 'target': lower_appends(node.get('target')), 'value': lower_appends(value['items'][0])}
        return {k: lower_appends(x) for k, x in node.items()}
    if isinstance(node, list):
        return [lower_appends(x) for x in node]
    return node


def tree_text(tree, text, hashes, p):
    """The tree with `alula_version` 0.36 and the hashes of its includes, keeping every other byte; a tree with a joining of one
    element is written whole in the form of 0.36 (the action `push`), in the compact form of the compiler."""
    new, count = tree_version.subn(r'\g<1>"0.36"', text)
    for old, fresh in hashes.items():
        new, n = re.subn(r'("hash"\s*:\s*")' + old + '(")', r'\g<1>' + fresh + r'\2', new)
        count += n
    expected = dict(tree, alula_version='0.36')
    if 'includes' in tree:
        expected['includes'] = [dict(inc, hash=hashes.get(inc['hash'], inc['hash'])) for inc in tree['includes']]
    lowered = lower_appends(expected)
    if lowered != expected:
        expected = lowered
        new = json.dumps(lowered, separators=(',', ':'), ensure_ascii=False)
        count += 1
    if not count or json.loads(new) != expected:
        raise ValueError(f'cannot change alula_version and library hashes alone: {p}')
    return new, expected


IDENT = r'[A-Za-zА-Яа-яЁё_$][\w]*|\$\{[^}]*\}'


def _ident_end(text, i):
    """The end of a name (`x`, `${x}`, `$x`) at `i`, or -1."""
    m = re.compile(IDENT).match(text, i)
    return m.end() if m else -1


def _closed(text, i, open_ch, close_ch):
    """The index after the balanced group that opens at `i` (quotes of its own are skipped), or -1."""
    depth = 0
    while i < len(text):
        c = text[i]
        if c in '"\'':
            q = c
            i += 1
            while i < len(text) and text[i] != q:
                i += 2 if text[i] == '\\' else 1
            if i >= len(text):
                return -1
        elif c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def _plain(text):
    """Whether a bracket group holds one expression: no comma of its own (keys, calls and nested literals have their commas inside)."""
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c in '"\'':
            q = c
            i += 1
            while i < len(text) and text[i] != q:
                i += 2 if text[i] == '\\' else 1
        elif c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
        elif c == ',' and depth == 0:
            return False
        i += 1
    return depth == 0 and i == len(text)


def _target_end(text, i):
    """The end of a target at `i`: a name, then fields and keys (`a.b[k].c`, the keys are balanced), or -1."""
    j = _ident_end(text, i)
    if j < 0:
        return -1
    while j < len(text):
        if text[j] == '.':
            k = _ident_end(text, j + 1)
            if k < 0:
                break
            j = k
        elif text[j] == '[':
            k = _closed(text, j, '[', ']')
            if k < 0:
                break
            j = k
        else:
            break
    return j


def action_form(cell, english):
    """One cell of actions with every whole action `target += [element]` as the action of one element: `target.push(element)` in
    English, `target.добавить(element)` in Russian. The action is read whole: the target with its fields and keys, `+=`, a bracket
    group balanced in itself (quotes, keys, calls, nested literals are one element: `[a[0]]`, `[f(1,2)]`, `[[1]]`); the element
    is one expression (no comma of its own). What is not the whole action — `x += [a] + [b]`, `[a, b]`, a text or a comment — is left."""
    out = []
    i = 0
    at = 0
    word = '.push(' if english else '.добавить('

    def left(upto):
        out.append(cell[i:upto])

    while True:
        k = cell.find('+=', at)
        if k < 0:
            break
        # the `+=` of a whole action: after it a bracket group, then the end of the cell, of the action or of the body (`}`)
        m = re.compile(r'\+=[ \t]*\[').match(cell, k)
        end = _closed(cell, m.end() - 1, '[', ']') if m else -1
        # ... and after the group the cell or the action ends: `x += [a] + [b]` is a joining of two lists, not the action
        tail = re.compile(r'[ \t]*(?=<br>|;|}|$)').match(cell, end)
        if not m or end < 0 or tail is None or not cell[m.end():end - 1].strip() or not _plain(cell[m.end():end - 1]):
            at = k + 2
            continue
        # the target ends right before `+=` and begins at the start of the cell or of the action
        a = k
        while a > 0 and cell[a - 1] in ' \t':
            a -= 1
        # the action begins at the start of the cell or right after `<br>`, `;` or `{` (the body of a loop or of a choice)
        cut = max(cell.rfind('<br>', 0, a), cell.rfind(';', 0, a), cell.rfind('{', 0, a))
        b = cut + 4 if cell.startswith('<br>', cut) else cut + 1
        while b < a and cell[b] in ' \t':
            b += 1
        if b >= a or _target_end(cell, b) != a:
            at = k + 2
            continue
        left(b)
        out.append(cell[b:a] + word + cell[m.end():end - 1] + ')')
        i = end
        at = end
    left(len(cell))
    return ''.join(out)


def cells(line):
    """The cells of a row: the indexes of their texts between the bars (a bar in quotes or brackets is not a separator)."""
    spans = []
    depth = 0
    i = 0
    start = None
    while i < len(line):
        c = line[i]
        if c in '"\'`':
            q = c
            i += 1
            while i < len(line) and line[i] != q:
                i += 2 if line[i] == '\\' else 1
        elif c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
        elif c == '\\':
            i += 1
        elif c == '|' and depth <= 0:
            if start is not None:
                spans.append((start, i))
            start = i + 1
        i += 1
    if start is not None:
        spans.append((start, len(line)))
    return spans


def action_columns(lines):
    """For every line: the cell that is the column of actions of its table (the header names it `Действия`/`Actions`), or none.
    The rows of a table go on until the header of the next one (a blank line between rows is still the table)."""
    rows = [line.strip().startswith('|') for line in lines]

    def separator(i):
        return i < len(lines) and re.fullmatch(r'\|(?:[ \t:\-|]+)\|?', lines[i].strip()) is not None

    def column(header):
        names = [lines[header][a:b].strip().lower() for a, b in cells(lines[header])]
        col = [n for n, name in enumerate(names) if name.strip(':') in ('действия', 'actions', 'действие', 'action')]
        return (col[0],) if len(col) == 1 else ()

    columns = [()] * len(lines)
    current = ()
    header_below = ()
    for i, line in enumerate(lines):
        if not rows[i]:
            continue
        if separator(i):
            current = header_below
        elif separator(i + 1):
            current = column(i)
            header_below = current
        else:
            columns[i] = current
    return columns


def appends_form(text, english):
    """The rows of a source with `xs += [x]` as the action of one element: `xs.push(x)` in an English file, `xs.добавить(x)` in a
    Russian one. Only the column of actions of a table, outside a fence; comments, data and texts of a row are left."""
    lines = text.split('\n')
    columns = action_columns(lines)
    fence = False
    for i, line in enumerate(lines):
        if line.lstrip().startswith('```'):
            fence = not fence
            continue
        if fence or not columns[i]:
            continue
        spans = cells(line)
        for n in columns[i]:
            if n < len(spans):
                a, b = spans[n]
                lines[i] = line[:a] + action_form(line[a:b], english) + line[b:]
                line = lines[i]
    return '\n'.join(lines)


def header_kind(text, p):
    """`machine`, `library`, or a refusal: a source names one machine or one library in its header, not both, not none."""
    found = header_of.findall(text)
    machines = [name for kind, name in found if kind == 'machine']
    libraries = [name for kind, name in found if kind == 'library']
    if machines and libraries:
        raise ValueError(f'{p}: the header names both a machine and a library; the migration does not know what the file is')
    if len(machines) > 1 or len(libraries) > 1:
        raise ValueError(f'{p}: the header names {"a machine" if machines else "a library"} more than once')
    if machines:
        if not machines[0]:
            raise ValueError(f'{p}: the header names no machine after `machine:`')
        return 'machine'
    if libraries:
        if not libraries[0]:
            raise ValueError(f'{p}: the header names no library after `library:`')
        return 'library'
    raise ValueError(f'{p}: the header names neither a machine nor a library; the migration does not know what the file is')


def migrate(paths, cli=None, dry=False):
    inputs = {Path(p).resolve() for p in candidates(paths)}
    sources = {}
    trees = {}
    for p in sorted(inputs):
        if p.name.endswith('.alula.md') or p.name == 'registry.md':
            text, crlf = decode(p.read_bytes())
            if header.search(text):
                moved_text = header.sub(r'\g<1>0.36\2', text)
                if p.name.endswith('.alula.md'):
                    moved_text = appends_form(moved_text, bool(re.search(r'^- language:[ \t]*en[ \t]*$', moved_text, re.M))
                                              or '.en.alula.md' in p.name)
                sources[p] = [moved_text, crlf]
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
    if dry:
        return len(sources) + len(trees)
    kinds = {p: header_kind(sources[p][0], p) for p in sources if p.name.endswith('.alula.md')}
    machines = [p for p, kind in kinds.items() if kind == 'machine']
    libraries = [p for p, kind in kinds.items() if kind == 'library']
    if (pairs or machines) and not cli:
        raise ValueError('pass --alula (a checked CLI of 0.36): every machine is proved admissible in its new form before any write, '
                         'and paired trees are rebuilt')
    if libraries and not cli:
        raise ValueError('pass --alula (a checked CLI of 0.36): a library is proved by the machine that includes it')
    # A library is proved by a machine of the migration that includes it; a library no machine includes is not proved.
    included = set()
    for p in machines:
        for line in sources[p][0].split('\n'):
            m = file_line.match(line)
            if m:
                included.add((p.parent / m[1]).resolve())
    for p in libraries:
        if p not in included:
            raise ValueError(f'{p}: a library that no machine of the migration includes is not proved: include a machine that uses it')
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
        # Every machine is proved admissible in its new form before anything is written: it is compiled in the staged folder with
        # a checked CLI of 0.36, and the migration goes on only when the compiler exits with 0 and leaves a tree of 0.36 that loads.
        # A source of 0.35 may read the whole record where the input is read; the rule of 0.36 refuses it, as it refuses anything else
        # the file does not pass. A library has no tree of its own: its proof is the machine that includes it.
        if cli:
            version = subprocess.run([cli, '--version'], capture_output=True, text=True, encoding='utf-8', errors='replace')
            if version.returncode or not version.stdout.startswith('alula 0.36.'):
                raise ValueError(f'the compiler {cli} is not a checked CLI of 0.36: {(version.stdout + version.stderr).strip()[:120]!r}')
            for p in sorted(sources):
                if p not in machines:
                    continue
                built = stage(p).with_suffix('.built.json')
                run = subprocess.run([cli, 'compile', str(stage(p)), '-o', str(built)],
                                     capture_output=True, text=True, encoding='utf-8', errors='replace')
                tree = None
                if run.returncode == 0 and built.is_file():
                    try:
                        tree = json.loads(built.read_bytes())
                    except ValueError:
                        tree = None
                if tree is None or not isinstance(tree, dict) or tree.get('kind') != 'machine' or tree.get('alula_version') != '0.36':
                    raise ValueError(f'{p}: does not pass the check of 0.36 in its new form; the migration stops before any write. '
                                     f'The compiler said:\n{(run.stdout + run.stderr).strip()[-1500:]}')
                loaded = subprocess.run([cli, 'check', str(built)], capture_output=True, text=True, encoding='utf-8', errors='replace')
                if loaded.returncode != 0:
                    raise ValueError(f'{p}: the tree of 0.36 does not load; the migration stops before any write. '
                                     f'The compiler said:\n{(loaded.stdout + loaded.stderr).strip()[-1500:]}')
        for p in pairs:
            new, expected, crlf = moved[p]
            target = stage(p)
            rebuilt_path = target.with_suffix('.rebuilt.json')
            subprocess.run([cli, 'compile', str(stage(pairs[p])), '-o', str(rebuilt_path)], check=True)
            rebuilt = json.loads(rebuilt_path.read_bytes())
            if rebuilt != expected:
                raise ValueError(f'rebuilt tree differs from the original beyond alula_version and library '
                                 f'hashes: {p}: {difference(rebuilt, expected)}')
            # the pair is written as the compiler writes it (the same tree; its form is the form of 0.36)
            moved[p] = (rebuilt_path.read_bytes().decode('utf-8'), expected, moved[p][2])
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
