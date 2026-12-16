import json
from pathlib import Path
import runpy
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
migration = runpy.run_path(str(root / 'tools/migrate-alula-234.py'))


class Migration(unittest.TestCase):
    def test_context(self):
        for left, middle, right in [('не', 'и', 'или'), ('not', 'and', 'or')]:
            expr = f'{left} a {middle} b {right} c'
            original = ('- alula_version: 0.33\n- revision: 58\n' + expr +
                        '\n| ' + expr + ' |  | "' + expr + '" |\n'
                        '### State\n| сигнал(не засчитан) | не убывает |\n'
                        '@@@\nlet x = "' + '$' + '{' + expr + '}" // ' + expr + '\n@@@').replace('@@@', chr(96)*3)
            out = migration['migrate_md'](original)
            self.assertIn('- revision: 58\n' + expr, out)
            self.assertIn(r'| !a && b \|\| c |  | "' + expr + '" |', out)
            self.assertIn('| сигнал(не засчитан) | не убывает |', out)
            self.assertIn('"{0}{{!a && b || c}}" // '.format('$') + expr, out)
            self.assertEqual(out, migration['migrate_md'](out))

    def test_nested_actions_and_signal_columns(self):
        old = ('- alula_version: 0.33\n  - if not done then { finish() }\n'
               '| name | signals | condition |\n'
               '| gate | stop, not counted | active or waiting |')
        out = migration['migrate_md'](old)
        self.assertIn('if !done then', out)
        self.assertIn(r'| stop, not counted | active \|\| waiting |', out)

    def test_failure_leaves_sources_intact(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'machine.alula.json'
            source = p.with_suffix('.md')
            source.write_text('- alula_version: 0.33\n- revision: 57\n')
            p.write_text(json.dumps(dict(kind='machine', revision=57, alula_version='0.33')))
            before = (p.read_bytes(), source.read_bytes())
            with self.assertRaises(FileNotFoundError):
                migration['migrate']([folder], str(Path(folder) / 'missing-cli'))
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


if __name__ == '__main__':
    unittest.main()
