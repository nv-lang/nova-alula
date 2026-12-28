"""Regression test of tools/migrate-alula-236.py (0.35 -> 0.36) on the examples of the release 0.35.3.

    python3 tools/test_migrate_236.py [--alula ./target/alula]

The sources and the paired trees of `caller` and `callee` with the library of the pause are taken from the base commit
of 0.36 (4a8960f) and migrated in a temporary folder; the result must be the pinned 0.36 kit byte for byte."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE = '4a8960f'
KIT_036 = 'aa83263'
FILES = ['caller.alula.md', 'callee.alula.md', 'libs/pause.alula.md', 'caller.alula.json', 'callee.alula.json', 'registry.md', 'journal.md']
# the files the migration moves: the sources, the trees and the registry; the journal is copied as it is
MOVED = [name for name in FILES if name.endswith(('.alula.md', '.alula.json', 'registry.md'))]

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--alula', default=str(ROOT / 'target' / 'alula'))
args, REST = parser.parse_known_args()
migrate = runpy.run_path(str(ROOT / 'tools' / 'migrate-alula-236.py'))['migrate']
CLI = str(Path(args.alula).resolve())


def kit_036(name):
    return subprocess.check_output(['git', 'show', f'{KIT_036}:examples/{name}'], cwd=ROOT)


def base_files(folder):
    for name in FILES:
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(subprocess.check_output(['git', 'show', f'{BASE}:examples/{name}'], cwd=ROOT))


def state(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob('*')) if p.is_file()}


def callee_read(folder, name):
    return (Path(folder) / name).read_text(encoding='utf-8')


class Migrate(unittest.TestCase):
    def test_kit_of_the_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base_files(folder)
            self.assertEqual(migrate([str(folder)], CLI, dry=True), len(MOVED))
            self.assertEqual(migrate([str(folder)], CLI), len(MOVED))
            for name in FILES:
                self.assertEqual((folder / name).read_bytes(), kit_036(name), name)
            # the second pass finds nothing to move and changes no byte
            before = state(folder)
            self.assertEqual(migrate([str(folder)], CLI), 0)
            self.assertEqual(state(folder), before)
            # a dry run writes nothing
            self.assertEqual(migrate([str(folder)], CLI, dry=True), 0)

    def test_every_tree_of_the_examples_is_canonical(self):
        """The review of 896eac2: a tree of the kit holds no joining of one element (it is the action `push`), is written in the
        compact form of the compiler, and is the tree of its source of 0.35 after the migration — by structure, with no
        difference but the hash of an include or the names of the official table."""
        lower = FORMS['lower_appends']
        names_only = FORMS['names_only']
        dumps = lambda tree: json.dumps(tree, ensure_ascii=False, separators=(',', ':'))  # noqa: E731
        every_word = {}
        for table in FORMS['OFFICIAL_NAMES'].values():
            every_word.update(table['words'])
            every_word.update(table.get('inner', {}))
        tracked = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', '-z', KIT_036, 'examples'], cwd=ROOT).decode().split('\0')
        trees = [name for name in tracked if name.endswith('.alula.json')]
        self.assertGreaterEqual(len(trees), 14)
        for name in trees:
            raw = kit_036(name.removeprefix('examples/'))
            tree = json.loads(raw)
            self.assertIn(raw.decode('utf-8'), (dumps(tree), dumps(tree) + '\n'), name)
            self.assertEqual(lower(tree), tree, f'{name}: a joining of one element is not the action push')
            base = json.loads(subprocess.check_output(['git', 'show', f'{BASE}:{name}'], cwd=ROOT).decode('utf-8'))
            expected = lower(dict(base, alula_version='0.36'))
            if expected == tree:
                continue
            # the hash of an include is that of the library after the migration: not compared
            for inc in expected.get('includes', []):
                inc['hash'] = 'hash'
            kept = json.loads(raw.decode('utf-8'))
            for inc in kept.get('includes', []):
                inc['hash'] = 'hash'
            self.assertTrue(kept == expected or names_only(kept, expected, every_word),
                             f'{name}: differs from the migrated tree of 0.35 by more than the names of the kit')

    def test_dry_run_and_the_files_out_of_the_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base_files(folder)
            before = state(folder)
            self.assertEqual(migrate([str(folder)], CLI, dry=True), len(MOVED))
            self.assertEqual(state(folder), before)
            migrate([str(folder)], CLI)
            after = state(folder)
            self.assertEqual(after['journal.md'], before['journal.md'])
            # a source of another version is not moved
            (folder / 'old.alula.md').write_text('# Машина: Старая\n\n- machine: Old\n- alula_version: 0.34\n', encoding='utf-8')
            self.assertEqual(migrate([str(folder / 'old.alula.md')], CLI), 0)
            self.assertIn(b'alula_version: 0.34', (folder / 'old.alula.md').read_bytes())
            for name in ('caller.alula.md', 'callee.alula.md', 'libs/pause.alula.md'):
                self.assertIn(b'alula_version: 0.36', (folder / name).read_bytes())
            for name in ('caller.alula.json', 'callee.alula.json'):
                self.assertEqual(json.loads((folder / name).read_bytes())['alula_version'], '0.36')

    def test_a_stale_tree_stops_the_migration_before_any_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base_files(folder)
            tree = json.loads((folder / 'caller.alula.json').read_bytes())
            tree['revision'] = 77
            (folder / 'caller.alula.json').write_text(json.dumps(tree), encoding='utf-8')
            before = state(folder)
            with self.assertRaises(ValueError):
                migrate([str(folder)], CLI)
            self.assertEqual(state(folder), before)

    def test_a_library_outside_the_migration_and_a_wrong_hash_are_refused(self):
        for kind in ('outside', 'hash'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp) / 'kit'
                folder.mkdir()
                base_files(folder)
                (folder / 'libs' / 'pause.alula.md').write_bytes(
                    (folder / 'libs' / 'pause.alula.md').read_bytes().replace(b'alula_version: 0.35', b'alula_version: 0.36'))
                if kind == 'hash':
                    text = (folder / 'libs' / 'pause.alula.md').read_bytes()
                    (folder / 'libs' / 'pause.alula.md').write_bytes(text)
                    shutil.rmtree(folder / 'libs')
                    (folder / 'other').mkdir()
                    (folder / 'other' / 'pause.alula.md').write_bytes(text.replace(b'alula_version: 0.36', b'alula_version: 0.35'))
                before = state(folder.parent)
                with self.assertRaises(ValueError):
                    migrate([str(folder)], CLI)
                self.assertEqual(state(folder.parent), before)

    def test_a_read_of_the_whole_record_stops_the_migration_before_any_write(self):
        """A file of 0.35 reads the whole record in the initial value of a datum: 0.36 refuses it, so the file is named before a write."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base_files(folder)
            source = folder / 'callee.alula.md'
            plain = '| count | число>=0 | вход.count | — |'
            whole = '| count | число>=0 | если вход == вход { вход.count } иначе { 0 } | — |'
            text = source.read_text(encoding='utf-8')
            self.assertIn(plain, text)
            source.write_text(text.replace(plain, whole), encoding='utf-8')
            self.assertIn('если вход == вход'.encode(), source.read_bytes())
            before = state(folder)
            with self.assertRaisesRegex(ValueError, 'does not pass the check of 0.36'):
                migrate([str(folder)], CLI)
            self.assertEqual(state(folder), before)

    def test_a_machine_needs_a_checked_cli_of_036(self):
        """Without a compiler, with the CLI of 0.35.3 or with a program that is not the compiler, nothing is written:
        a machine is proved admissible in its new form before any write."""
        plain = '| count | число>=0 | вход.count | — |'
        whole = '| count | число>=0 | если вход == вход { вход.count } иначе { 0 } | — |'
        for kind in ('none', '0.35.3', 'true', 'whole'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                base_files(folder)
                for name in ('caller.alula.json', 'callee.alula.json'):
                    (folder / name).unlink()
                if kind == 'whole':
                    source = folder / 'callee.alula.md'
                    text = source.read_text(encoding='utf-8')
                    self.assertIn(plain, text)
                    source.write_text(text.replace(plain, whole), encoding='utf-8')
                before = state(folder)
                cli = {'none': None, '0.35.3': '/tmp/alula-0.35.3', 'true': '/bin/true', 'whole': CLI}[kind]
                self.assertEqual(migrate([str(folder)], cli, dry=True), len(MOVED) - 2)
                self.assertEqual(state(folder), before)
                with self.assertRaises(ValueError):
                    migrate([str(folder)], cli)
                self.assertEqual(state(folder), before)

    def test_a_tree_whose_source_reads_the_whole_record_keeps_the_version_of_its_source(self):
        """A checked compilation of a file of 0.35 that reads the whole record gives a tree of 0.35 that loads: a tree of 0.36
        would be refused by the rule of 0.36."""
        plain = '| count | число>=0 | вход.count | — |'
        whole = '| count | число>=0 | если вход == вход { вход.count } иначе { 0 } | — |'
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base_files(folder)
            source = folder / 'callee.alula.md'
            text = source.read_text(encoding='utf-8')
            source.write_text(text.replace(plain, whole), encoding='utf-8')
            tree = folder / 'out.alula.json'
            done = subprocess.run([CLI, 'compile', str(source), '-o', str(tree)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertEqual(json.loads(tree.read_bytes())['alula_version'], '0.35')
            self.assertEqual(subprocess.run([CLI, 'check', str(tree)], capture_output=True).returncode, 0)

    def test_the_header_of_every_moved_source_is_judged(self):
        """A machine whose header has two spaces after `machine:`, a file that names neither a machine nor a library, one that
        names both and a library that no machine of the migration includes: the migration refuses before a write."""
        plain = '| count | число>=0 | вход.count | — |'
        whole = '| count | число>=0 | если вход == вход { вход.count } иначе { 0 } | — |'
        for kind in ('spaced machine', 'neither', 'both', 'lone library'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                base_files(folder)
                callee = folder / 'callee.alula.md'
                text = callee.read_text(encoding='utf-8')
                if kind == 'spaced machine':
                    callee.write_text(text.replace('| count | число>=0 | вход.count | — |', whole)
                                      .replace('- machine: callee', '- machine:  callee'), encoding='utf-8')
                elif kind == 'neither':
                    callee.write_text(text.replace('- machine: callee', '- note: callee'), encoding='utf-8')
                elif kind == 'both':
                    callee.write_text(text.replace('- machine: callee', '- machine: callee\n- library: also'), encoding='utf-8')
                else:
                    for name in FILES:
                        if name.endswith(('.alula.md', '.alula.json')) and name != 'libs/pause.alula.md':
                            (folder / name).unlink()
                    (folder / 'registry.md').unlink()
                    (folder / 'journal.md').unlink()
                before = state(folder)
                with self.assertRaises(ValueError):
                    migrate([str(folder)], CLI)
                self.assertEqual(state(folder), before)

    def test_pairs_need_the_compiler(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base_files(folder)
            before = state(folder)
            with self.assertRaises(ValueError):
                migrate([str(folder)])
            self.assertEqual(state(folder), before)




FORMS = runpy.run_path(str(ROOT / 'tools' / 'migrate-alula-236.py'))


HEADER = '| Событие | Условие | Действия | Куда |\n|---|---|---|---|\n'
HEADER_R = HEADER
HEADER_EN = '| Event | Where | Actions | Go |\n|---|---|---|---|\n'


class Forms(unittest.TestCase):
    """The action of one element in the migrator: a source row `xs += [x]` becomes the action, a tree `add` of one item becomes `push`."""

    def test_rows_of_a_source(self):
        form = FORMS['appends_form']
        russian = ('# Машина: Пример\n\n| Событие | Условие | Действия | Куда |\n|---|---|---|---|\n'
                   '| сигнал(стоп) |  | answered += [side]<br>журнал("x", a: "y += [1]") | Жду |\n'
                   '```\nfoo += [1]\n```\n'
                   '| сбой |  | lines[session].probes += [1] | Жду |\n| сбой |  | xs += [1, 2] | Жду |\n'
                   '| сбой |  | xs += [] | Жду |\n')
        moved = form(russian, False)
        self.assertIn('| answered.добавить(side)<br>журнал("x", a: "y += [1]") |', moved)
        self.assertIn('| lines[session].probes.добавить(1) |', moved)
        self.assertIn('```\nfoo += [1]\n```', moved)
        self.assertIn('| xs += [1, 2] |', moved)
        self.assertIn('| xs += [] |', moved)
        english = form(HEADER + '| response(result) |  | answered += [party] | Join |', True)
        self.assertEqual(english, HEADER + '| response(result) |  | answered.push(party) | Join |')
        # the same row in a Russian file is not an English action
        self.assertIn('| answered.добавить(party) |', form(HEADER_R + '| a |  | answered += [party] | Go |', False))

    def test_the_names_of_the_official_kit(self):
        """The Russian sources of the kit are what the migration makes of 0.35: the words of the author in Russian, the keys by rows."""
        form = FORMS['official_names']
        table = FORMS['official_table']
        for name, machine in (('callee', 'callee'), ('caller', 'caller'), ('fan', 'fan')):
            base = subprocess.check_output(['git', 'show', f'{BASE}:examples/{name}.alula.md'], cwd=ROOT).decode('utf-8')
            moved = form(FORMS['appends_form'](FORMS['header'].sub(r'\g<1>0.36\2', base), False), False)
            now = kit_036(f'{name}.alula.md').decode('utf-8')
            # the hash of the library is written by the migration after the library itself: not compared here
            self.assertEqual([l for l in moved.split('\n') if not l.startswith('- Хеш:')], [l for l in now.split('\n') if not l.startswith('- Хеш:')], name)
        pause = subprocess.check_output(['git', 'show', f'{BASE}:examples/libs/pause.alula.md'], cwd=ROOT).decode('utf-8')
        self.assertEqual(form(FORMS['header'].sub(r'\g<1>0.36\2', pause), False), kit_036('libs/pause.alula.md').decode('utf-8'))
        # the second pass changes nothing; a file that only shares the name of the machine is left as it is
        self.assertEqual(form(kit_036('fan.alula.md').decode('utf-8'), False), kit_036('fan.alula.md').decode('utf-8'))
        self.assertIsNone(table('# Машина: Веер\n\n- machine: fan\n- alula_version: 0.36\n'))
        self.assertIsNone(table(kit_036('batch.alula.md').decode('utf-8')))

    def test_the_names_never_reach_another_file(self):
        """The review of 5ac1ec5: the step is gated by the content, not by an identifier. A byte that differs is another file."""
        form = FORMS['official_names']
        names_only = FORMS['names_only']
        fan = FORMS['appends_form'](FORMS['header'].sub(r'\g<1>0.36\2', subprocess.check_output(
            ['git', 'show', f'{BASE}:examples/fan.alula.md'], cwd=ROOT).decode('utf-8')), False)
        # the profile of a party holds a line that looks like a key of the file: in the kit nothing of it is a declaration
        touched = fan.replace('"lens:" + сторона', '"- Сторона: lens" + сторона')
        self.assertNotEqual(touched, fan)
        # ... and a file that is not the kit (one byte differs) is not renamed at all: not the profile, not a datum, not a name
        self.assertEqual(form(touched, False), touched)
        self.assertEqual(form(fan + '\n', False), fan + '\n')
        self.assertEqual(form(fan.replace('| answered | []строка | [] | — |', '| answered | []строка | [1] | — |'), False),
                         fan.replace('| answered | []строка | [] | — |', '| answered | []строка | [1] | — |'))
        # in the kit itself the profile keeps its text and only the party is renamed
        self.assertIn('"- Сторона: lens" + сторона' if '"- Сторона: lens" + сторона' in fan else '"lens:" + сторона', form(fan, False))
        self.assertIn('| линза | — | machine callee |', form(fan, False))
        # a foreign library that says `- library: pause` and has the same field is another file
        foreign = '# Библиотека: Чужая\n\n- library: pause\n- alula_version: 0.36\n\n## Данные\n\n| имя | тип | начальное |\n|---|---|---|\n| author | строка | "" |\n'
        self.assertEqual(form(foreign, False), foreign)
        # the paired tree: a difference is allowed in the places of internal names and in references by name, by the words of the table
        words = {'ASK_TERM': 'СРОК_ЗАПРОСА', 'to_send': 'к_отправке', 'agent': 'агент'}
        self.assertTrue(names_only({'params': [{'name': 'СРОК_ЗАПРОСА'}], 'a': {'op': 'name', 'name': 'k_otpravke'}},
                                   {'params': [{'name': 'ASK_TERM'}], 'a': {'op': 'name', 'name': 'to_send'}}, words))
        self.assertTrue(names_only({'parties': [{'name': 'агент'}], 'states': [{'party': 'агент'}]},
                                   {'parties': [{'name': 'agent'}], 'states': [{'party': 'agent'}]}, words))
        # ... and nowhere else: another place with a word of the table, a word the table does not know, a reference that is not
        # the same reference, a list of another length
        self.assertFalse(names_only({'machine': 'СРОК_ЗАПРОСА'}, {'machine': 'ASK_TERM'}, words))
        self.assertFalse(names_only({'params': [{'name': 'ИНОЕ'}]}, {'params': [{'name': 'ASK_TERM'}]}, words))
        self.assertFalse(names_only({'params': [{'name': 'СРОК_ЗАПРОСА', 'type': 'число'}]}, {'params': [{'name': 'ASK_TERM', 'type': 'строка'}]}, words))
        self.assertFalse(names_only({'params': [{'name': 'СРОК_ЗАПРОСА'}]}, {}, words))
        self.assertFalse(names_only({'a': {'op': 'lit', 'name': 'СРОК_ЗАПРОСА'}}, {'a': {'op': 'lit', 'name': 'ASK_TERM'}}, words))
        self.assertFalse(names_only({'ends': [{'answer': {'text': 'СРОК_ЗАПРОСА'}}]}, {'ends': [{'answer': {'text': 'ASK_TERM'}}]}, words))

    def test_a_file_that_is_not_the_kit_is_migrated_without_the_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base_files(folder)
            # a note of the owner in two files of the pair: they are not the kit any more, and they stay as they were, in agreement
            for name in ('callee.alula.md', 'caller.alula.md'):
                own = folder / name
                own.write_bytes(own.read_bytes() + '\nЗаметка владельца файла.\n'.encode('utf-8'))
            self.assertEqual(migrate([str(folder)], CLI), len(MOVED))
            moved = callee_read(folder, 'callee.alula.md')
            self.assertIn('- alula_version: 0.36', moved)
            self.assertIn('| label | строка | вход.label | — |', moved)
            self.assertIn('| agent | agent | agent(итог строка) |', moved)
            self.assertIn('| label | task |', callee_read(folder, 'caller.alula.md'))
            self.assertIn('журнал("child_answered", answer: итог.answer', callee_read(folder, 'caller.alula.md'))
            # the pair that is the kit is renamed in the same run

    def test_the_whole_action(self):
        """The review of b9eff93: the action is read whole, with its brackets, keys, calls and nested literals."""
        form = FORMS['appends_form']

        def moved(actions):
            head = HEADER + '| a |  | '
            return form(head + actions + ' | Go |', False)[len(head):-len(' | Go |')]

        # the whole action with a key, a call, a nested literal and quotes: one element
        self.assertEqual(moved('xs += [a[0]]<br>xs += [f(1, 2)]<br>xs += [[1]]'),
                         'xs.добавить(a[0])<br>xs.добавить(f(1, 2))<br>xs.добавить([1])')
        self.assertEqual(moved('m[k]["a,b]"].t += [g(x, [1, 2])]'), 'm[k]["a,b]"].t.добавить(g(x, [1, 2]))')
        self.assertEqual(moved('xs += ["a]b"]'), 'xs.добавить("a]b")')
        self.assertEqual(moved('xs += [{ a: 1 }]'), 'xs.добавить({ a: 1 })')
        # what is not the action of one element is left as it was
        for same in ('x += [a] + [b]', 'x += [a] + y', 'x += [a, b]', 'x += []', 'x += ys', 'x = y += [a]',                      'f(x += [a])', 'x += [a', 'x. += [a]', 'x += [a][0]', 'x += [a]:'):
            with self.subTest(actions=same):
                self.assertEqual(moved(same), same)
        # two actions of one cell, the second after the first
        self.assertEqual(moved('x += [a] + [b]<br>y += [c]'), 'x += [a] + [b]<br>y.добавить(c)')
        self.assertEqual(moved('x += [a]; y += [b]'), 'x.добавить(a); y.добавить(b)')
        # the first action is whole even when the second is not
        self.assertEqual(moved('x += [a] ; y += [b'), 'x.добавить(a) ; y += [b')

    def test_nested_blocks(self):
        """The review of 586fe47: an action inside the body of a loop or of a choice, on both languages."""
        form = FORMS['appends_form']

        def moved(actions, english=False):
            head = (HEADER_EN if english else HEADER) + '| a |  | '
            return form(head + actions + ' | Go |', english)[len(head):-len(' | Go |')]

        self.assertEqual(moved('for i in [party] { answered += [i] }<br>journal("x", p: party)'),
                         'for i in [party] { answered.добавить(i) }<br>journal("x", p: party)')
        self.assertEqual(moved('for i in [party] { answered += [i] }', True), 'for i in [party] { answered.push(i) }')
        self.assertEqual(moved('для и из [сторона] { гнездо += [и] }; lost += [p]'), 'для и из [сторона] { гнездо.добавить(и) }; lost.добавить(p)')
        self.assertEqual(moved('для и из [сторона] { гнездо += [и] }', True), 'для и из [сторона] { гнездо.push(и) }')
        self.assertEqual(moved('if c { x += [a]; y += [b] } else { z += [c] }', True),
                         'if c { x.push(a); y.push(b) } else { z.push(c) }')
        self.assertEqual(moved('если у { x += [a] } иначе { для и из xs { y += [и] } }'),
                         'если у { x.добавить(a) } иначе { для и из xs { y.добавить(и) } }')
        # the braces of a literal are not the start of an action: a record before the target
        self.assertEqual(moved('x += [{ a: 1 }]; y += [b]'), 'x.добавить({ a: 1 }); y.добавить(b)')
        # the action of the body is still not one element; the text of a condition is left (the action of the body is read)
        self.assertEqual(moved('for i in xs { x += [a] + [b] }', True), 'for i in xs { x += [a] + [b] }')
        self.assertEqual(moved('if x += [a] { y += [b] }', True), 'if x += [a] { y.push(b) }')
        self.assertEqual(moved('for i in [x += [a]] { y += [b] }', True), 'for i in [x += [a]] { y.push(b) }')

    def test_only_the_column_of_actions(self):
        form = FORMS['appends_form']
        # the column of the condition, a column of data, a row without a header, a list, a comment, a text and a fence are left
        text = (HEADER + '| x += [a] | x += [a] | answered += [party] | Go |\n'
                '| сбой | x += [a] |  | x += [a] |\n'
                '\n| имя | тип | x += [a] |\n|---|---|---|\n| a | число | x += [a] |\n'
                '\n- x += [a]\n\n<!-- x += [a] -->\n'
                '\n"вызов x += [a]"\n\n```\n| a |  | x += [a] |\n```\n')
        self.assertEqual(form(text, False), text.replace('| answered += [party] |', '| answered.добавить(party) |'))
        # a table goes on after a blank line: its rows are still rows of the column
        self.assertIn('| x.добавить(a) | Go |', form(HEADER + '| a |  | x += [a] | Go |\n\n| b |  | x += [a] | Go |', False))
        # the header in English names the column too
        self.assertIn('| answered.push(a) |', form(HEADER_EN + '| a |  | answered += [a] | Go |', True))

    def test_tree(self):
        lower = FORMS['lower_appends']
        one = {'do': 'add', 'target': {'name': 'x'}, 'value': {'op': 'list', 'items': [{'op': 'lit', 'value': 1}]}}
        tree = {'actions': [one, {'do': 'add', 'target': {'name': 'x'}, 'value': {'op': 'list', 'items': [1, 2]}},
                            {'do': 'add', 'target': {'name': 'x'}, 'value': {'op': 'name', 'name': 'ys'}},
                            {'do': 'for_each', 'var': 'i', 'in': {'op': 'name', 'name': 'xs'}, 'body': [dict(one)]}]}
        moved = lower(tree)
        self.assertEqual(moved['actions'][0], {'do': 'push', 'target': {'name': 'x'}, 'value': {'op': 'lit', 'value': 1}})
        self.assertEqual(moved['actions'][1]['do'], 'add')
        self.assertEqual(moved['actions'][2]['do'], 'add')
        self.assertEqual(moved['actions'][3]['body'][0]['do'], 'push')
        # the tree of the call is not changed
        self.assertEqual(tree['actions'][0]['do'], 'add')

    def test_a_tree_of_035_never_carries_push(self):
        """A file of 0.35 with the action is refused by the compiler, and its `+= [x]` gives a tree of 0.35 with `add`, with and
        without the check; a tree of 0.35 that carries `push` does not load."""
        if not Path(CLI).is_file():
            self.skipTest('pass --alula')
        source = subprocess.check_output(['git', 'show', f'{BASE}:examples/fan.alula.md'], cwd=ROOT).decode('utf-8')
        with __import__('contextlib').ExitStack() as stack:
            folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            for name in ('registry.md', 'journal.md', 'callee.alula.md', 'callee.alula.json', 'libs/pause.alula.md'):
                target = folder / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(subprocess.check_output(['git', 'show', f'{BASE}:examples/{name}'], cwd=ROOT))

            def run(text, *more):
                path = folder / 'fan.alula.md'
                path.write_text(text, encoding='utf-8')
                return subprocess.run([CLI, 'compile', str(path), '-o', str(folder / 'fan.alula.json'), '--force', *more],
                                      capture_output=True, text=True, encoding='utf-8', errors='replace')

            kept = run(source, '--no-check')
            self.assertEqual(kept.returncode, 0, kept.stderr)
            tree = json.loads((folder / 'fan.alula.json').read_bytes())
            self.assertEqual(tree['alula_version'], '0.35')
            self.assertNotIn(b'"do":"push"', (folder / 'fan.alula.json').read_bytes())
            self.assertIn(b'"do":"add"', (folder / 'fan.alula.json').read_bytes())
            with_action = run(source.replace('answered += [сторона]', 'answered.добавить(сторона)'), '--no-check')
            self.assertEqual(with_action.returncode, 1)
            self.assertIn('0.36', with_action.stderr)
            tree = json.loads((folder / 'fan.alula.json').read_bytes())
            tree['alula_version'] = '0.36'

            def push_of(node):
                if isinstance(node, dict):
                    value = node.get('value')
                    if node.get('do') == 'add' and isinstance(value, dict) and value.get('op') == 'list' and len(value['items']) == 1:
                        return {'do': 'push', 'target': node['target'], 'value': value['items'][0]}
                    return {k: push_of(x) for k, x in node.items()}
                if isinstance(node, list):
                    return [push_of(x) for x in node]
                return node
            tree = push_of(tree)
            (folder / 'fan36.alula.json').write_text(json.dumps(tree, separators=(',', ':'), ensure_ascii=False), encoding='utf-8')
            current = subprocess.run([CLI, 'check', str(folder / 'fan36.alula.json')], capture_output=True, text=True)
            self.assertEqual(current.returncode, 0, current.stdout + current.stderr)
            tree['alula_version'] = '0.35'
            (folder / 'fan35.alula.json').write_text(json.dumps(tree, separators=(',', ':'), ensure_ascii=False), encoding='utf-8')
            loaded = subprocess.run([CLI, 'check', str(folder / 'fan35.alula.json')], capture_output=True, text=True)
            self.assertNotEqual(loaded.returncode, 0)
            self.assertIn('push', loaded.stdout + loaded.stderr)


if __name__ == '__main__':
    # the arguments of the test are parsed above; unittest reads the rest (`-v` is its own, `--alula` is not)
    unittest.main(argv=[sys.argv[0]] + REST)
