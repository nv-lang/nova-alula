"""Regression test of tools/migrate-alula-236.py (0.35 -> 0.36) on the examples of the release 0.35.3.

    python3 tools/test_migrate_236.py [--alula ./target/alula]

The sources and the paired trees of `caller` and `callee` with the library of the pause are taken from the base commit
of 0.36 (4a8960f) and migrated in a temporary folder; the result must be the kit of the repository byte for byte."""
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
FILES = ['caller.alula.md', 'callee.alula.md', 'libs/pause.alula.md', 'caller.alula.json', 'callee.alula.json', 'registry.md', 'journal.md']
# the files the migration moves: the sources, the trees and the registry; the journal is copied as it is
MOVED = [name for name in FILES if name.endswith(('.alula.md', '.alula.json', 'registry.md'))]

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--alula', default=str(ROOT / 'target' / 'alula'))
args, REST = parser.parse_known_args()
migrate = runpy.run_path(str(ROOT / 'tools' / 'migrate-alula-236.py'))['migrate']
CLI = str(Path(args.alula).resolve())


def base_files(folder):
    for name in FILES:
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(subprocess.check_output(['git', 'show', f'{BASE}:examples/{name}'], cwd=ROOT))


def state(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob('*')) if p.is_file()}


class Migrate(unittest.TestCase):
    def test_kit_of_the_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base_files(folder)
            self.assertEqual(migrate([str(folder)], CLI, dry=True), len(MOVED))
            self.assertEqual(migrate([str(folder)], CLI), len(MOVED))
            for name in FILES:
                self.assertEqual((folder / name).read_bytes(), (ROOT / 'examples' / name).read_bytes(), name)
            # the second pass finds nothing to move and changes no byte
            before = state(folder)
            self.assertEqual(migrate([str(folder)], CLI), 0)
            self.assertEqual(state(folder), before)
            # a dry run writes nothing
            self.assertEqual(migrate([str(folder)], CLI, dry=True), 0)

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


if __name__ == '__main__':
    # the arguments of the test are parsed above; unittest reads the rest (`-v` is its own, `--alula` is not)
    unittest.main(argv=[sys.argv[0]] + REST)
