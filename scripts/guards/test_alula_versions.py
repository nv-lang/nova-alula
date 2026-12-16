"""Mutate each release source in memory. Historical examples and revision are controls."""
from pathlib import Path
import runpy
import subprocess
import unittest

root = Path(__file__).resolve().parents[2]
guard = runpy.run_path(str(Path(__file__).with_name('check-alula-versions.py')))
paths = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root).decode().split('\0')
files = {p: (root / p).read_text(encoding='utf-8-sig') for p in paths if guard['relevant'](p)}


def errors(snapshot):
    failures = []
    guard['check'](snapshot, lambda path, msg: failures.append(path))
    return failures


class ReleaseGuard(unittest.TestCase):
    def test_release(self):
        self.assertEqual(errors(files), [])

    def test_mutations(self):
        cases = [
            ('README.md', 'nova-oracle-0.1.18-windows', 'nova-oracle-0.1.13-windows'),
            ('README.md', 'Load the Nova Oracle 0.1.18', 'Load the Nova Oracle 0.1.13'),
            ('nova.toml', '0.34.0', '0.34.1'),
            ('src/alula_cli/help.nv', '0.34.0', '0.34.1'),
            ('README.md', 'version = "0.34.0"', 'version = "0.34.1"'),
            ('src/machine_table/json.nv', 'ALULA_VERSION = "0.34"', 'ALULA_VERSION = "0.33"'),
            ('src/machine_table/json.nv', '=> [ALULA_VERSION]', '=> ["0.33"]'),
            ('src/machine_table/json.nv', ', ALULA_VERSION]', ']'),
            ('src/machine_text/lang.nv', ', ALULA_VERSION]', ']'),
            ('src/machine_text/library.nv', 'format != ALULA_VERSION', 'format != "0.33"'),
            ('src/machine_text/machine.nv', 'js(ALULA_VERSION)', 'js("0.33")'),
            ('src/machine_text/render_states.nv', 'alula_version: $' + '{ALULA_VERSION}', 'alula_version: 0.33'),
            ('src/machine_text/render_states.nv', 'tree_version != ALULA_VERSION', 'tree_version != "0.33"'),
            ('src/machine/schema/machine-2.schema.json', '["0.34",', '["0.33",'),
            ('src/machine_manifest/artifact_v2.nv', '0.34.0', '0.34.1'),
            ('src/machine/host.nv', r'\nalula_version: 0.34', r'\nalula_version: 0.33'),
            ('examples/echo.alula.json', '0.34', '0.33'),
            ('examples/echo.alula.md', '0.34', '0.33'),
            ('spec/samples/agent-step.en.alula.md', '0.34', '0.33'),
            ('libs/pause.alula.md', '0.34', '0.33'),
        ]
        for suffix in ('', '.en'):
            spec = 'spec/alula-spec' + suffix + '.md'
            cases.extend([(spec, '0.34', '0.33'), (spec, '"0.34"', '"0.33"')])
        for path, old, new in cases:
            with self.subTest(path=path, old=old):
                self.assertIn(old, files[path])
                changed = dict(files)
                changed[path] = files[path].replace(old, new, 1)
                result = errors(changed)
                if path == 'nova.toml':
                    self.assertIn('src/alula_cli/help.nv', result)
                else:
                    self.assertIn(path, result)

    def test_non_release_fields(self):
        changed = dict(files)
        changed['examples/echo.alula.md'] = changed['examples/echo.alula.md'].replace('revision: 1', 'revision: 87')
        changed['examples/echo.alula.json'] = changed['examples/echo.alula.json'].replace('"revision":1', '"revision":87')
        changed['src/machine_table/json.nv'] = changed['src/machine_table/json.nv'].replace('"2.25",', '"2.24", "2.25",')
        changed['src/machine_text/v227_test.nv'] = '- alula_version: 0.32'
        changed['spec/alula-changelog.md'] = 'version 0.31'
        self.assertEqual(errors(changed), [])


if __name__ == '__main__':
    unittest.main()
