"""Перенос деревьев и тестовых сценариев JSON формата 2.26."""

import json
import os
import re
import sys

from alula_226_markdown import split_top


# ---- деревья -----------------------------------------------------------------------------------------------------------------------------------

def migrate_tree(path, text, run):
    try:
        tree = json.loads(text)
    except ValueError as e:
        run.place(path, 1, 'дерево', 'не JSON: %s' % e)
        return None
    if not isinstance(tree, dict) or tree.get('format') != 'machine/2':
        return None
    v = tree.get('alula_version')
    if v == '2.26':
        return None
    if v != '2.25':
        run.place(path, 1, 'дерево', 'alula_version %s: скрипт переносит только 2.25 -> 2.26' % v)
        return None
    if tree.get('fragments') or tree.get('includes'):
        run.place(path, 1, 'дерево', 'дерево с фрагментами или подключениями: перенесите файл машины и пересоберите дерево `alula compile`')
        return None
    counters = {p.get('counter') for p in tree.get('parties', []) if isinstance(p, dict)}
    data = []
    for d in tree.get('data', []):
        if d.get('name') in counters:
            continue
        d = {k: x for k, x in d.items() if k != 'writes'}
        data.append(d)
    out = {}
    for k, x in tree.items():
        if k == 'alula_version':
            x = '2.26'
        elif k == 'data':
            x = data
        out[k] = x
    compact = '\n' not in text.strip()
    if compact:
        return json.dumps(out, ensure_ascii=False, separators=(',', ':')) + ('\n' if text.endswith('\n') else '')
    return json.dumps(out, ensure_ascii=False, indent=2) + ('\n' if text.endswith('\n') else '')


def compile_tree(path, md, alula, run):
    """Дерево из перенесённого файла машины: `alula compile <md> -o <json> --force` (рядом лежат реестр и журнал хозяина)."""
    import subprocess
    if run.dry:
        run.changed.append(path)
        return
    with open(path, encoding='utf-8', newline='') as f:
        before = f.read()
    try:
        done = subprocess.run([alula, 'compile', md, '-o', path, '--force'], capture_output=True, text=True, encoding='utf-8')
    except OSError as e:
        sys.stderr.write('alula не запускается: %s\n' % e)
        sys.exit(2)
    if done.returncode != 0:
        first = [l for l in (done.stderr or done.stdout).splitlines() if l.strip()][:1]
        run.place(path, 1, 'дерево', 'alula compile не собрал дерево из %s: %s' % (os.path.basename(md), first[0] if first else 'код %d' % done.returncode))
        return
    with open(path, encoding='utf-8', newline='') as f:
        if f.read() != before:
            run.changed.append(path)


def canonical_tree(path, alula, run):
    """Дерево без файла машины после переноса полей — в канонический вид 2.26: `alula render` во временный файл рядом (реестр и журнал
    хозяина — рядом) и `alula compile` обратно; так в дереве чтения, выведенные проверкой (AL-138), как у дерева из файла машины."""
    import subprocess
    tmp_md = path[:-len('.alula.json')] + '.migrate-226.alula.md'
    try:
        done = subprocess.run([alula, 'render', path, '-o', tmp_md, '--force'], capture_output=True, text=True, encoding='utf-8')
        if done.returncode == 0:
            done = subprocess.run([alula, 'compile', tmp_md, '-o', path, '--force'], capture_output=True, text=True, encoding='utf-8')
        if done.returncode != 0:
            first = [l for l in (done.stderr or done.stdout).splitlines() if l.strip()][:1]
            # дерево, написанное руками, может нести то, чего нет в тексте 2.26 (свой сигнал машины, общие события без библиотеки): оно остаётся перенесённым полями
            run.notes.append('%s: заметка: дерево перенесено полями и не приведено к виду файла 2.26 (`alula render` + `alula compile`: %s); движок его читает' % (path, first[0] if first else 'код %d' % done.returncode))
    except OSError as e:
        sys.stderr.write('alula не запускается: %s\n' % e)
        sys.exit(2)
    finally:
        if os.path.exists(tmp_md):
            os.remove(tmp_md)


def data_order(tree):
    """Порядок `все_данные` машины 2.26: данные дерева по порядку (данные движка, данные библиотек, данные машины), затем счётчики сторон."""
    order = [d.get('name') for d in tree.get('data', []) if isinstance(d, dict)]
    order += [p.get('counter') for p in tree.get('parties', []) if isinstance(p, dict) and p.get('counter')]
    return order


def tree_of(machine_md, alula):
    """Дерево 2.26 перенесённой машины: файл `.alula.json` рядом (2.26) или `alula compile` в память; None — нет дерева."""
    import subprocess
    beside = machine_md[:-len('.alula.md')] + '.alula.json'
    if os.path.exists(beside):
        try:
            with open(beside, encoding='utf-8') as f:
                t = json.load(f)
            if t.get('alula_version') == '2.26':
                return t
        except ValueError:
            pass
    if not alula:
        return None
    done = subprocess.run([alula, 'compile', machine_md], capture_output=True, text=True, encoding='utf-8')
    if done.returncode != 0:
        return None
    try:
        return json.loads(done.stdout)
    except ValueError:
        return None


def migrate_tests(tests, machines, tree_paths, alula, run):
    """Тесты: формат `test/0` не меняется; в ожидании журнала `machine_data` (`журнал(все_данные)`) порядок данных — порядок 2.26
    (данные движка `контракт` и библиотек впереди, счётчики сторон, которые заводит загрузчик, — в конце)."""
    if not tests:
        return
    trees = None
    for path in tests:
        with open(path, encoding='utf-8', newline='') as f:
            text = f.read()
        if '"machine_data"' not in text:
            continue
        try:
            test = json.loads(text)
        except ValueError:
            run.place(path, 1, 'тест', 'не JSON')
            continue
        if trees is None:
            trees = {}
            for md in machines:
                t = tree_of(md, alula)
                if t:
                    trees[t.get('machine')] = t
            for tp in tree_paths:
                try:
                    with open(tp, encoding='utf-8') as f:
                        t = json.load(f)
                except ValueError:
                    continue
                if isinstance(t, dict) and t.get('alula_version') == '2.26' and t.get('machine') not in trees:
                    trees[t.get('machine')] = t
        tree = trees.get(test.get('machine'))
        if tree is None:
            run.place(path, 1, 'тест', 'нет дерева 2.26 машины `%s` для порядка `все_данные`: запустите скрипт с --alula и папкой машины' % test.get('machine'))
            continue
        order = data_order(tree)
        new = text
        for old in sorted(set(re.findall(r'"code":\s*"machine_data",\s*"params":\s*\{\s*"data":\s*"((?:[^"\\]|\\.)*)"', text))):
            value = json.loads('"%s"' % old)
            pairs = split_top(value, ';')
            # a datum that a library brought and the expected journal does not name (the reason of «Пауза» 0.9.1) is written with its initial value none
            have = {p.split('=', 1)[0].strip() for p in pairs}
            for inc in tree.get('includes', []):
                for n in (inc.get('brings') or {}).get('data', []):
                    d = [x for x in tree.get('data', []) if x.get('name') == n]
                    if n not in have and d and (d[0].get('initial') or {}).get('expr', {}).get('value', 0) is None:
                        pairs.append('%s=none' % n)
            rank = {n: k for k, n in enumerate(order)}
            keyed = [(rank.get(p.split('=', 1)[0].strip(), len(order) + k), p) for k, p in enumerate(pairs)]
            again = '; '.join(p for _, p in sorted(keyed, key=lambda x: x[0]))
            if again != value:
                new = new.replace('"%s"' % old, json.dumps(again, ensure_ascii=False))
        if new != text:
            run.changed.append(path)
            if not run.dry:
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(new)


def pause_tests(tests, alula, run):
    """Тесты машин, перенесённых на «Паузу» 0.9.1: ожидание данного `stop_reason` с кодом «Паузы» (`"pause_halt"`, `"cancel_request"`) — ожидание
    её данного `reason` (значение перечисления `ПричинаПаузы` дерева машины): «Пауза» 0.9.1 в данные машины не пишет."""
    if not run.pause_codes or not tests:
        return
    # the swaps per machine: the enumeration of «Пауза» of its tree (a Russian and an English machine have other JSON names of it)
    swaps = {}
    for md, code in run.pause_codes.items():
        t = tree_of(md, alula)
        if not t:
            continue
        mine = {}
        for v in t.get('types', {}).get('variants', []):
            vals = dict((w, n) for n, w in v.get('values', []))
            if 'cancel_request' in vals and 'pause_halt' in vals:
                for word in (code, 'cancel_request'):
                    case = vals['cancel_request'] if word == 'cancel_request' else vals['pause_halt']
                    mine['"stop_reason": "%s"' % word] = '"reason": {"$variant": "%s", "name": "%s"}' % (v['name'], case)
        if mine:
            swaps[t.get('machine')] = mine
    if not swaps:
        return
    for path in tests:
        with open(path, encoding='utf-8', newline='') as f:
            text = f.read()
        try:
            machine = json.loads(text).get('machine')
        except ValueError:
            continue
        if machine not in swaps:
            continue
        new = text
        for old, rep_ in swaps[machine].items():
            new = new.replace(old, rep_)
        if new != text:
            if path not in run.changed:
                run.changed.append(path)
            if not run.dry:
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(new)
