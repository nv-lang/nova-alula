"""Regression checks for the 0.37 to 0.38 language migration."""
import argparse
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
tool = runpy.run_path(str(ROOT / 'tools' / 'migrate-alula-238.py'))
migrate = tool['migrate']
lib_hash = tool['lib_hash']
CLI = None
SOURCE = '082874013c7cb29de1cc1d4688cbd86c455d0065'  # v0.37.0
TARGET = '0261e48beb5b87afe04dc3f2f96348b4c718c6bc'  # v0.38.0


def example(commit, path):
    return subprocess.check_output(['git', 'show', f'{commit}:examples/{path}'], cwd=ROOT)


class Migration(unittest.TestCase):
    def test_kit(self):
        paths = ['pausable.alula.md', 'pausable.alula.json', 'libs/pause.en.alula.md', 'registry.md', 'journal.md']
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'libs').mkdir()
            baseline = {}
            for path in paths:
                baseline[path] = example(SOURCE, path)
                (root / path).write_bytes(baseline[path])
            self.assertEqual(len(migrate([root], dry=True)), 4)
            self.assertEqual({p: (root / p).read_bytes() for p in paths}, baseline)
            self.assertEqual(len(migrate([root])), 4)
            self.assertEqual(migrate([root]), [])
            for path in paths:
                self.assertEqual((root / path).read_bytes(), example(TARGET, path), path)

            if CLI:
                built = root / 'compiled.json'
                subprocess.run([CLI, 'compile', root / paths[0], '-o', built], check=True)
                self.assertEqual(json.loads(built.read_bytes()), json.loads((root / paths[1]).read_bytes()))

    def test_header_only_and_missing_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library = root / 'wait.alula.md'
            lib = '# Library: Wait\r\n- library: wait\r\n- alula_version: 0.37\r\n'
            library.write_bytes(lib.encode())
            machine = root / 'machine.alula.md'
            text = ('# Machine: Example\r\n- machine: Example\r\n- revision: 85\r\n- alula_version: 0.37\r\n'
                    '\r\n## Includes\r\n### Wait\r\n- File: wait.alula.md\r\n'
                    f'- Hash: {lib_hash(lib)}\r\n\r\n## States\r\n~~~text\r\n- alula_version: 0.37\r\n~~~\r\n')
            machine.write_bytes(text.encode())
            with self.assertRaisesRegex(ValueError, 'include the library in the migration'):
                migrate([machine])
            self.assertEqual(machine.read_bytes(), text.encode())

            self.assertEqual(migrate([root]), [machine, library])
            new_lib = lib.replace('0.37', '0.38')
            expected = text.replace('0.37', '0.38', 1).replace(lib_hash(lib), lib_hash(new_lib))
            self.assertEqual(machine.read_bytes(), expected.encode())
            self.assertEqual(library.read_bytes(), new_lib.encode())

    def test_json_includes_change_only_the_declared_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib = '# Library: Wait\n- library: wait\n- alula_version: 0.37\n'
            (root / 'wait.alula.md').write_text(lib)
            tree = root / 'machine.alula.json'
            original = {'kind': 'machine', 'revision': 9, 'alula_version': '0.37', 'title': '0.37',
                        'includes': [{'file': 'wait.alula.md', 'hash': lib_hash(lib)}]}
            tree.write_text(json.dumps(original, indent=2))
            self.assertEqual(len(migrate([root])), 2)
            expected = dict(original, alula_version='0.38')
            expected['includes'] = [dict(original['includes'][0], hash=lib_hash(lib.replace('0.37', '0.38')))]
            self.assertEqual(tree.read_text(), json.dumps(expected, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--alula', type=lambda path: Path(path).resolve())
    args, unittest_args = parser.parse_known_args()
    CLI = args.alula
    unittest.main(argv=[__file__, *unittest_args])
