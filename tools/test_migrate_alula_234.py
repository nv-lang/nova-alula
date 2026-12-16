import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

root = Path(__file__).resolve().parents[1]
migration = runpy.run_path(str(root / 'tools/migrate-alula-234.py'))

# `cli compile <source> -o <tree>` copies `<original>.tree` from the folder in `FAKE_DIR`;
# a `<original>.fail` makes it exit 1.
fake_cli = '''#!%s
import sys
import os
source = os.path.join(os.environ['FAKE_DIR'], os.path.basename(sys.argv[2]))
if os.path.exists(source + '.fail'):
    sys.exit(1)
open(sys.argv[4], 'wb').write(open(source + '.tree', 'rb').read())
''' % sys.executable


def pair(folder, tree_text, rebuilt, source='- alula_version: 0.33\n- machine: Verdict\n'):
    p = Path(folder) / 'verdict.alula.json'
    p.write_bytes(tree_text.encode())
    p.with_suffix('.md').write_text(source)
    Path(str(p.with_suffix('.md')) + '.tree').write_text(rebuilt)
    return p


class Migration(unittest.TestCase):
    def test_context(self):
        for left, middle, right in [('не', 'и', 'или'), ('not', 'and', 'or')]:
            expr = f'{left} a {middle} b {right} c'
            original = ('- alula_version: 0.33\n- revision: 58\n' + expr +
                        '\n| Event | Condition |\n| --- | --- |\n| go | ' + expr + ' |\n'
                        '### State\n| сигнал(не засчитан) | не убывает |\n'
                        '@@@\nlet x = "' + '$' + '{' + expr + '}" // ' + expr + '\n@@@').replace('@@@', chr(96)*3)
            out = migration['migrate_md'](original)
            self.assertIn('- revision: 58\n' + expr, out)
            self.assertIn('| go | !a && b \\|\\| c |', out)
            self.assertIn('| сигнал(не засчитан) | не убывает |', out)
            self.assertIn('"{0}{{!a && b || c}}" // '.format('$') + expr, out)
            self.assertEqual(out, migration['migrate_md'](out))

    def test_only_code_takes_operators(self):
        prose = ('- Title: Ждать и не искать\n- Reads: not ready and waiting\n'
                 '| name | kind | description |\n| не найдено | not ready | ждать и не искать; or go |\n'
                 '| gate | human или agent по настройке keeper | — |\n'
                 '| end | when | response |\n| --- | --- | --- |\n| Halted | human или agent | — |\n'
                 '- если готово и не занят\n')
        out = migration['migrate_md']('- alula_version: 0.33\n' + prose + '  - if not done then { finish() }\n')
        self.assertEqual(out, '- alula_version: 0.34\n' + prose + '  - if !done then { finish() }\n')

    def test_expression_lines(self):
        old = ('- alula_version: 0.33\n- Инвариант: не готово и (ждёт или занят)\n- Except: not ready and set\n')
        self.assertEqual(migration['migrate_md'](old),
                         '- alula_version: 0.34\n- Инвариант: !готово && (ждёт || занят)\n- Except: !ready && set\n')

    def test_registry_gets_only_the_header(self):
        old = ('- alula_version: 0.33\n- Title: Ждать и смотреть\n\n'
               '| name | reads | writes |\n|---|---|---|\n'
               '| start_process | objects: the process and its log | not found |\n'
               '```text\na and b\n```\n')
        self.assertEqual(migration['migrate_md'](old, True), old.replace('0.33', '0.34'))
        self.assertEqual(migration['migrate_md']('- alula_version: 0.34\n| a | b |\n', True),
                         '- alula_version: 0.34\n| a | b |\n')

    def test_wrapped_conditions_and_action_cells(self):
        for op, actions in [('или', 'Действия'), ('or', 'Actions')]:
            source = ('- alula_version: 0.33\n~~~\na ' + op + '\n b\n~~~\n'
                      '| ' + actions + ' | title |\n|---|---|\n'
                      '| ok = a ' + op + ' b | a ' + op + ' b |')
            out = migration['migrate_md'](source)
            self.assertIn('a ||\n b', out)
            self.assertIn(r'| ok = a \|\| b | a ' + op + ' b |', out)

    def test_scanner_gaps(self):
        old = ('- alula_version: 0.33\n| Event | Condition | To |\n| --- | --- | --- |\n'
               '| стоп | и b |\n| go | or b |\n| call | сигнал(не засчитан) |\n'
               '   - stop or wait\n\t- not ready\n~~~\nready and set\n~~~\n')
        out = migration['migrate_md'](old)
        self.assertIn('| стоп | && b |', out)
        self.assertIn(r'| go | \|\| b |', out)
        self.assertIn('| call | сигнал(не засчитан) |', out)
        self.assertIn('   - stop || wait\n\t- !ready\n~~~\nready && set\n~~~', out)

    def test_failure_leaves_sources_intact(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'machine.alula.json'
            source = p.with_suffix('.md')
            source.write_text('- alula_version: 0.33\n- revision: 57\n')
            p.write_text(json.dumps(dict(kind='machine', revision=57, alula_version='0.33')))
            before = (p.read_bytes(), source.read_bytes())
            with self.assertRaisesRegex(ValueError, '--alula'):
                migration['migrate']([folder])
            self.assertEqual(before, (p.read_bytes(), source.read_bytes()))

    def test_second_run_and_revision(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'machine.alula.json'
            old = dict(kind='machine', revision=71, alula_version='0.33', value='and')
            p.write_text(json.dumps(old))
            migrate = migration['migrate']
            self.assertEqual(migrate([folder], dry=True), 1)
            self.assertEqual(json.loads(p.read_bytes()), old)
            self.assertEqual(migrate([folder]), 1)
            before = p.read_bytes()
            self.assertEqual(json.loads(before), dict(old, alula_version='0.34'))
            self.assertEqual(migrate([folder]), 0)
            self.assertEqual(before, p.read_bytes())

    def test_tree_keeps_its_bytes_and_crlf(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'machine.alula.json'
            old = '{\r\n  "kind": "machine",\r\n  "revision": 5,\r\n  "alula_version": "0.33",\r\n  "x": "and"\r\n}\r\n'
            p.write_bytes(old.encode())
            migration['migrate']([folder])
            self.assertEqual(p.read_bytes(), old.replace('"0.33"', '"0.34"').encode())

    def test_crlf_sources(self):
        old = '- alula_version: 0.33\r\n- machine: Verdict\r\n\r\n```\r\na and b\r\n```\r\n'
        self.assertEqual(migration['migrate_md'](old.replace('\r\n', '\n')).replace('\n', '\r\n'),
                         old.replace('0.33', '0.34').replace('a and b', 'a && b'))

    def test_paired_tree(self):
        tree = dict(kind='machine', machine='Verdict', alula_version='0.33', title='Hand-written')
        rebuilt = '{\n  "machine": "Verdict",\n  "kind": "machine",\n  "alula_version": "0.34",\n  "title": "Hand-written"\n}\n'
        hand = json.dumps(tree, indent=2, ensure_ascii=False) + '\n'
        with tempfile.TemporaryDirectory() as folder:
            cli = Path(folder) / 'alula'
            cli.write_text(fake_cli)
            cli.chmod(0o755)
            self.enterContext(mock.patch.dict(os.environ, FAKE_DIR=folder))
            p = pair(folder, hand, rebuilt)
            self.assertEqual(migration['migrate']([folder], str(cli)), 2)
            self.assertEqual(p.read_bytes(), hand.replace('"0.33"', '"0.34"').encode())
            self.assertIn('0.34', p.with_suffix('.md').read_text())

    def test_divergent_tree_refuses_the_whole_set(self):
        tree = dict(kind='machine', machine='Verdict', alula_version='0.33', title='Hand-written')
        rebuilt = json.dumps(dict(tree, alula_version='0.34', title='Verdict')) + '\n'
        other = json.dumps(dict(kind='machine', alula_version='0.33'))
        with tempfile.TemporaryDirectory() as folder:
            cli = Path(folder) / 'alula'
            cli.write_text(fake_cli)
            cli.chmod(0o755)
            self.enterContext(mock.patch.dict(os.environ, FAKE_DIR=folder))
            p = pair(folder, json.dumps(tree) + '\n', rebuilt)
            lone = Path(folder) / 'lone.alula.json'
            lone.write_text(other)
            before = (p.read_bytes(), p.with_suffix('.md').read_bytes(), lone.read_bytes())
            with self.assertRaisesRegex(ValueError, 'beyond alula_version and library hashes: .*title'):
                migration['migrate']([folder], str(cli))
            self.assertEqual(before, (p.read_bytes(), p.with_suffix('.md').read_bytes(), lone.read_bytes()))

    def test_include_hash_follows_the_migrated_library(self):
        machine = '- alula_version: 0.33\n- library: pause\n- File: pause.alula.md\n- Hash: %s\n'
        with tempfile.TemporaryDirectory() as folder:
            lib_hash = migration['previous']['lib_hash']
            lib_text = 'library: Пауза\n- alula_version: 0.33\n'
            Path(folder, 'pause.alula.md').write_text(lib_text)
            new = lib_hash(lib_text.replace('0.33', '0.34'))
            tree = dict(kind='machine', alula_version='0.33', includes=[dict(name='pause', file='pause.alula.md',
                                                                           hash=lib_hash(lib_text))])
            rebuilt = '{ "kind": "machine", "alula_version": "0.34", "includes": [{"name": "pause",\n'
            rebuilt += '  "file": "pause.alula.md", "hash": "%s"}] }\n' % new
            hand = json.dumps(tree, indent=4) + '\n'
            cli = Path(folder) / 'alula'
            cli.write_text(fake_cli)
            cli.chmod(0o755)
            self.enterContext(mock.patch.dict(os.environ, FAKE_DIR=folder))
            p = pair(folder, hand, rebuilt, machine % lib_hash(lib_text))
            self.assertEqual(migration['migrate']([folder], str(cli)), 3)
            self.assertEqual(p.read_bytes(), hand.replace(lib_hash(lib_text), new).replace('"0.33"', '"0.34"').encode())
            self.assertIn('- Hash: ' + new, p.with_suffix('.md').read_text())
            self.assertIn('0.34', Path(folder, 'pause.alula.md').read_text())

    def test_stale_include_hash_refuses(self):
        machine = '- alula_version: 0.33\n- machine: Verdict\n'
        lib_hash = migration['previous']['lib_hash']
        tree = dict(kind='machine', alula_version='0.33', includes=[dict(name='pause', file='pause.alula.md', hash='000000000000')])
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'pause.alula.md').write_text('library: Пауза\n- alula_version: 0.34\n')
            rebuilt = json.dumps(dict(tree, alula_version='0.34')) + '\n'
            cli = Path(folder) / 'alula'
            cli.write_text(fake_cli)
            cli.chmod(0o755)
            self.enterContext(mock.patch.dict(os.environ, FAKE_DIR=folder))
            p = pair(folder, json.dumps(tree) + '\n', rebuilt, machine)
            with self.assertRaisesRegex(ValueError, 'beyond alula_version and library hashes: .*includes'):
                migration['migrate']([folder], str(cli))
            self.assertEqual(json.loads(p.read_bytes()), tree)

    def test_failed_compile_writes_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            cli = Path(folder) / 'alula'
            cli.write_text(fake_cli)
            cli.chmod(0o755)
            self.enterContext(mock.patch.dict(os.environ, FAKE_DIR=folder))
            p = pair(folder, '{"kind": "machine", "alula_version": "0.33"}', '{}')
            Path(str(p.with_suffix('.md')) + '.fail').write_text('')
            before = (p.read_bytes(), p.with_suffix('.md').read_bytes())
            with self.assertRaises(subprocess.CalledProcessError):
                migration['migrate']([folder], str(cli))
            self.assertEqual(before, (p.read_bytes(), p.with_suffix('.md').read_bytes()))

    def test_nested_hashes_do_not_depend_on_filename_order(self):
        digest = migration['previous']['lib_hash']
        header = '- alula_version: 0.33\n'
        with tempfile.TemporaryDirectory() as folder:
            a, b, c = [Path(folder, name + '.alula.md') for name in 'abc']
            c.write_text(header)
            b.write_text(header + '- File: c.alula.md\n- Hash: ' + digest(c.read_text()))
            a.write_text(header + '- File: b.alula.md\n- Hash: ' + digest(b.read_text()))
            self.assertEqual(migration['migrate']([folder]), 3)
            self.assertIn(digest(b.read_text()), a.read_text())
            self.assertIn(digest(c.read_text()), b.read_text())

    def test_library_hashes(self):
        lib_hash, lib_text = migration['previous']['lib_hash'], 'library: Пауза\n- alula_version: 0.33\n'
        machine = '- alula_version: 0.33\n- library: pause\n- File: pause.alula.md\n- Hash: %s\n'
        other = json.dumps(dict(kind='machine', alula_version='0.33'))
        def files(folder, declared):
            p = Path(folder, 'sub', 'verdict.alula.json')
            p.parent.mkdir()
            Path(folder, 'sub', 'pause.alula.md').write_text(lib_text)
            p.write_text(other)
            Path(folder, 'sub', 'lib.alula.md').write_text(machine % declared)
            return p
        with tempfile.TemporaryDirectory() as folder:
            p = files(folder, lib_hash(lib_text))
            with self.assertRaisesRegex(ValueError, 'outside the migration'):
                migration['migrate']([Path(folder, 'sub', 'lib.alula.md')])
            self.assertIn(lib_hash(lib_text), Path(folder, 'sub', 'lib.alula.md').read_text())
            self.assertEqual(migration['migrate']([folder, str(p.parent)]), 3)
            new = lib_hash(lib_text.replace('0.33', '0.34'))
            self.assertIn('- Hash: ' + new, Path(folder, 'sub', 'lib.alula.md').read_text())
            self.assertIn('0.34', Path(folder, 'sub', 'pause.alula.md').read_text())
        with tempfile.TemporaryDirectory() as folder:
            p = files(folder, '000000000000')
            lib = Path(folder, 'sub', 'lib.alula.md')
            before = (p.read_bytes(), lib.read_bytes(), Path(folder, 'sub', 'pause.alula.md').read_bytes())
            with self.assertRaisesRegex(ValueError, 'hash does not match'):
                migration['migrate']([folder, str(p.parent)])
            self.assertEqual(before, (p.read_bytes(), lib.read_bytes(),
                                      Path(folder, 'sub', 'pause.alula.md').read_bytes()))

    def test_tree_with_includes_needs_its_source(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'a.alula.json').write_text(json.dumps(
                dict(kind='machine', alula_version='0.33', includes=['x'])))
            with self.assertRaisesRegex(ValueError, 'with includes'):
                migration['migrate']([folder])

    def test_cli_reports_errors_without_traceback(self):
        script = str(root / 'tools/migrate-alula-234.py')
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'a.alula.json').write_text(json.dumps(dict(kind='machine', alula_version='0.33')))
            Path(folder, 'a.alula.md').write_text('- alula_version: 0.33\n')
            for flags in ([], ['--dry-run']):
                run = subprocess.run([sys.executable, '-I', script, *flags, folder], capture_output=True, text=True)
                self.assertEqual(run.returncode, 1, run)
                self.assertIn('--alula', run.stderr)
                self.assertNotIn('Traceback', run.stderr)


if __name__ == '__main__':
    unittest.main()
