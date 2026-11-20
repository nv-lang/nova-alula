#!/usr/bin/env python3
"""Перенос файлов Алулы с 0.32 на 0.33 (вид стороны `сервис`, AL-161, 2026-11-20).

Зачем: 0.33 — версия без переходного периода: она вводит вид стороны `сервис` (AL-161);
узлы и ключи дерева `machine/2` не меняются, меняются шапка и `alula_version` дерева.
Машина без сервисов переносится без правок тела; сервис требует записи в реестре хозяина
(`## Services`).

Что переносит:
  - шапка: `- alula_version: 0.32` — `- alula_version: 0.33`;
  - подключение библиотеки: `- Хеш:` — по новому тексту библиотеки (шапка входит в хеш);
  - дерево `*.alula.json`: `alula_version` — `0.33`; рядом файл машины и задан `--alula` — дерево
    пересобирается `alula compile` (слова типов в дереве — str/f64).

Запуск: `python tools/migrate-alula-233.py [--dry-run] [--alula <программа alula>] <файл или папка>…`
(папки — рекурсивно); код 0 — перенесено (или нечего), 1 — остались места, 2 — ошибка запуска.
`--dry-run` ничего не пишет. `--selftest` — регрессионный тест: шапка переносится, дерево
пересобирается, повторный запуск ничего не меняет.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


class Run:
    def __init__(self, dry):
        self.dry = dry
        self.changed = []
        self.places = []

    def place(self, path, line, kind, todo):
        one = '%s:%d: %s: %s' % (path, line, kind, todo)
        if one not in self.places:
            self.places.append(one)


def lib_hash(text):
    """Хеш библиотеки (раздел 9): по правилу скрипта 2.26 (`lib_hash` в `tools/migrate-alula-226.py`)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('m226', os.path.join(HERE, 'migrate-alula-226.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.lib_hash(text)


def header_line(lines):
    """Шапка: `- alula_version: 0.32` — `0.33` (скан без остановки на первом `## `)."""
    n = 0
    for i, l in enumerate(lines):
        if re.match(r'^(-\s+)?alula_version:\s*0\.32\s*$', l):
            lines[i] = re.sub(r'0\.32\s*$', '0.33', l)
            n += 1
    return n


def hashes(lines, path, run, texts=None):
    """`- Хеш:` подключения — хеш файла библиотеки рядом с машиной; библиотека, переносимая этим же
    запуском, хешируется по её НОВОМУ тексту."""
    n = 0
    for i, l in enumerate(lines):
        mf = re.match(r'^- (?:Файл|File): (\S+)\s*$', l)
        if not mf or i + 1 >= len(lines):
            continue
        mh = re.match(r'^- (Хеш|Hash): ([0-9a-f]{12})\s*$', lines[i + 1])
        if not mh:
            continue
        lib = os.path.join(os.path.dirname(path) or '.', mf.group(1))
        key = os.path.normcase(os.path.abspath(lib))
        if texts is not None and key in texts:
            text = texts[key]
        elif os.path.exists(lib):
            with open(lib, encoding='utf-8') as f:
                text = f.read()
        else:
            continue
        h = lib_hash(text)
        if h != mh.group(2):
            lines[i + 1] = '- %s: %s' % (mh.group(1), h)
            n += 1
    return n


def migrate_md(path, text, run, hash_texts=None):
    lines = text.replace('\r\n', '\n').split('\n')
    n = header_line(lines)
    if hash_texts is not False:
        n += hashes(lines, path, run, hash_texts)
    if not n:
        return None
    return '\n'.join(lines)


TYPE_WORDS = {'text': 'str', 'float': 'f64'}


def conv_type(s):
    """Words of a type expression: `text` -> `str`, `float` -> `f64`; a literal set keeps its values (`"text"` is a value, not a word)."""
    out = []
    i = 0
    in_q = False
    esc = False
    while i < len(s):
        c = s[i]
        if in_q:
            out.append(c)
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == '"':
                in_q = False
            i += 1
            continue
        if c == '"':
            in_q = True
            out.append(c)
            i += 1
            continue
        if c.isalnum() or c == '_':
            j = i
            while j < len(s) and (s[j].isalnum() or s[j] == '_'):
                j += 1
            w = s[i:j]
            out.append(TYPE_WORDS.get(w, w))
            i = j
            continue
        out.append(c)
        i += 1
    return ''.join(out)


TYPE_KEYS = ('type', 'result', 'input_type')


def conv_words(node):
    """Type positions of a tree: the keys `type`, `result`, `input_type` at any depth (declarations, party fields, tools; not expressions)."""
    changed = False
    if isinstance(node, dict):
        for k, v in node.items():
            if k in TYPE_KEYS and isinstance(v, str):
                n = conv_type(v)
                if n != v:
                    node[k] = n
                    changed = True
            elif isinstance(v, (dict, list)):
                if conv_words(v):
                    changed = True
    elif isinstance(node, list):
        for item in node:
            if conv_words(item):
                changed = True
    return changed


def dump_tree(tree, text):
    return json.dumps(tree, ensure_ascii=False, separators=(',', ':')) + ('\n' if text.endswith('\n') else '')


def migrate_tree(path, text, run):
    try:
        tree = json.loads(text)
    except ValueError:
        return None
    if not isinstance(tree, dict) or ('kind' not in tree and 'alula_version' not in tree):
        return None
    ver = tree.get('alula_version')
    if ver == '0.32':
        tree['alula_version'] = '0.33'
        return dump_tree(tree, text)
    if ver == '0.33':
        # a tree without a source file is converted in place; a tree with a source is rebuilt by `alula compile`
        if conv_words(tree):
            return dump_tree(tree, text)
        return None
    return None


def candidates(paths):
    for p in paths:
        if os.path.isdir(p):
            for d, dirs, files in os.walk(p):
                dirs[:] = sorted(x for x in dirs if x not in ('.git', 'target', 'node_modules'))
                for f in sorted(files):
                    if f.endswith('.md') or f.endswith('.alula.json') or f.endswith('.alula.test.json'):
                        yield os.path.join(d, f)
        else:
            yield p


def write(path, old, new, run):
    if new is None or new == old:
        return False
    if '\r\n' in old and '\r\n' not in new:
        new = new.replace('\n', '\r\n')
    run.changed.append(path)
    if not run.dry:
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(new)
    return True


SELFTEST_MD = '''# Машина: Пробa

- machine: Probe
- alula_version: 0.32

## Данные

| имя | тип | начальное |
|---|---|---|
| пары | словарь[строка, число] | [] |
'''


def selftest(alula):
    """Регрессионный тест: шапка 0.32 переносится на 0.33, дерево пересобирается, повторный запуск
    ничего не меняет."""
    import contextlib
    import io as sio
    import shutil
    import tempfile
    if not alula:
        alula = os.path.normpath(os.path.join(HERE, '..', 'target', 'alula.exe'))
    if not os.path.exists(alula):
        sys.stderr.write('самотесту нужна программа alula (ключ --alula или переменная ALULA), нет: %s\n' % alula)
        return 2
    tmp = tempfile.mkdtemp(prefix='migrate233-selftest-')
    try:
        md = os.path.join(tmp, 'probe.alula.md')
        with open(md, 'w', encoding='utf-8', newline='') as f:
            f.write(SELFTEST_MD)
        out = sio.StringIO()
        with contextlib.redirect_stdout(out):
            rc1 = main(['--alula', alula, md])
        first = out.getvalue()
        with open(md, encoding='utf-8') as f:
            body = f.read()
        out = sio.StringIO()
        with contextlib.redirect_stdout(out):
            rc2 = main(['--alula', alula, md])
        second = out.getvalue()
        # a pair of 0.32 without --alula: the tree is flagged for a rebuild (places, exit 1)
        md2 = os.path.join(tmp, 'probe2.alula.md')
        with open(md2, 'w', encoding='utf-8', newline='') as f:
            f.write(SELFTEST_MD)
        with open(os.path.join(tmp, 'probe2.alula.json'), 'w', encoding='utf-8', newline='') as f:
            f.write('{"kind":"machine","alula_version":"0.32","machine":"Probe","revision":1}')
        out = sio.StringIO()
        with contextlib.redirect_stdout(out):
            rc3 = main([tmp])
        flagged = out.getvalue()
        ok = rc1 == 0 and rc2 == 0 and 'alula_version: 0.33' in body and 'мест 0' in first and 'файлов 0' in second
        ok = ok and rc3 == 1 and 'пересоберите' in flagged
        if ok:
            print('самотест migrate-alula-233: ок (шапка 0.33; повтор — файлов 0)')
            return 0
        sys.stderr.write('САМОТЕСТ КРАСНЫЙ: rc1=%d rc2=%d\n--- текст:\n%s--- первый запуск:\n%s--- второй:\n%s'
                         % (rc1, rc2, body, first, second))
        return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv):
    paths, dry, alula, selftest_mode = [], False, os.environ.get('ALULA') or None, False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--dry-run':
            dry = True
        elif a == '--selftest':
            selftest_mode = True
        elif a == '--alula':
            if i + 1 >= len(argv):
                sys.stderr.write('--alula: нужен путь к программе alula\n')
                return 2
            alula = argv[i + 1]
            i += 1
        elif a.startswith('--'):
            sys.stderr.write('неизвестный ключ %s\n' % a)
            return 2
        else:
            paths.append(a)
        i += 1
    if selftest_mode:
        if paths:
            sys.stderr.write('--selftest не берёт путей\n')
            return 2
        return selftest(alula)
    if not paths:
        sys.stderr.write('запуск: python tools/migrate-alula-233.py [--dry-run] [--alula <программа alula>] <файл или папка>...\n'
                         '        python tools/migrate-alula-233.py --selftest [--alula <программа alula>] — регрессионный тест\n')
        return 2
    for p in paths:
        if not os.path.exists(p):
            sys.stderr.write('нет пути: %s\n' % p)
            return 2
    if alula and not os.path.exists(alula):
        sys.stderr.write('нет программы alula: %s\n' % alula)
        return 2
    run = Run(dry)
    trees = []
    docs = []
    for path in candidates(paths):
        try:
            with open(path, encoding='utf-8', newline='') as f:
                text = f.read()
        except (UnicodeDecodeError, OSError) as e:
            sys.stderr.write('%s: не прочитан как UTF-8: %s\n' % (path, e))
            return 2
        if path.endswith('.alula.json'):
            trees.append((path, text))
        elif re.search(r'^# ', text[:2000], re.M):
            docs.append((path, text))
    planned = {}
    for path, text in docs:
        new = migrate_md(path, text, run, False)
        planned[os.path.normcase(os.path.abspath(path))] = text if new is None else new
    for path, text in docs:
        base = planned[os.path.normcase(os.path.abspath(path))]
        lines = base.split('\n')
        write(path, text, '\n'.join(lines) if hashes(lines, path, run, planned) else base, run)
    for path, text in trees:
        md = path[:-len('.alula.json')] + '.alula.md'
        new = migrate_tree(path, text, run)
        if new is None and md not in run.changed:
            continue
        if new is None:
            new = text
        if os.path.exists(md) and alula:
            if dry:
                run.changed.append(path)
                continue
            done = subprocess.run([os.path.abspath(alula), 'compile', md, '-o', path, '--force'], capture_output=True, text=True, encoding='utf-8')
            if done.returncode != 0:
                first = [l for l in (done.stderr or done.stdout).splitlines() if l.strip()][:1]
                run.place(path, 1, 'дерево', 'alula compile не собрал дерево из %s: %s' % (os.path.basename(md), first[0] if first else 'код %d' % done.returncode))
                write(path, text, new, run)
            else:
                run.changed.append(path)
        else:
            write(path, text, new, run)
            if os.path.exists(md):
                run.place(path, 1, 'дерево', 'рядом файл машины %s: пересоберите дерево `alula compile` (или запустите скрипт с --alula <программа>)' % os.path.basename(md))
    verb = 'изменился бы' if dry else 'перенесён'
    for p in run.changed:
        print('%s: %s' % (verb, p))
    for p in run.places:
        print(p)
    print('итог: файлов %d, мест %d' % (len(run.changed), len(run.places)))
    return 1 if run.places else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
