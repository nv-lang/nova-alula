import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('migrate_registry', ROOT / 'tools/migrate-host-registry.py')
MIGRATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATE)
# the encoder is the CLI built from the sources under test: its name is the one of the platform (`alula.exe` on Windows).
# A CLI of another build answers another `alula_version`, and the output of the migration is compared with the kit.
ENCODER = ROOT / ('target/alula.exe' if os.name == 'nt' else 'target/alula')


class RegistryMigrationTest(unittest.TestCase):
    def test_real_methodology_72_fixture_exact_generated_output(self):
        output = MIGRATE.migrate(ROOT / 'src/machine/registry72_v1.fixture', ENCODER)
        expected = (ROOT / 'src/machine/registry72_v2.fixture').read_text(encoding='utf-8')
        self.assertEqual(output, expected)
        self.assertIn('language: en\n', output)
        self.assertNotIn('language: EN\n', output)
        code = output.split('## Tools\n', 1)[1].split('```alula\n', 1)[1].split('```', 1)[0]
        self.assertEqual(len(code.splitlines()), 72)
        rows = [line for line in output.splitlines() if line.startswith('| ') and not line.startswith('| name')]
        self.assertEqual(len(rows), 72)
        self.assertIn('## Types: session', output)
        self.assertIn('## Types: runner', output)

    def test_generated_72_tools_full_types_tail_named_set_and_enum_values(self):
        source = '''## Types: contracts
| type | kind | members |
|---|---|---|
| Input | record | value: text; index: full {text: (int, float)} |
| Answer | variant | Done(value: text); Empty |
| Choice | enum | Yes = "да\\u{1F680}"; No = "no" |
## Tools
| name | parameters | result | class | reads | writes |
|---|---|---|---|---|---|
'''
        for i in range(72):
            source += (f'| tool_{i} | input: Input; ...labels: text | DecodeOutcome([]Answer) '
                       '| acting | objects: the file | objects: the log |\n')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'registry.md'
            path.write_text(source, encoding='utf-8')
            output = MIGRATE.migrate(path, ENCODER)
        # The native command checks full typed equality before returning any output.
        declarations = [line for line in output.splitlines() if line.startswith('tool_')]
        metadata = [line for line in output.splitlines() if line.startswith('| tool_')]
        self.assertEqual(len(declarations), 72)
        self.assertEqual(len(metadata), 72)
        self.assertIn('## Types: contracts', output)
        self.assertIn('index full_map[str, (int, f64)]', output)
        self.assertIn('...labels: str', output)
        self.assertIn('Yes = "да', output)
        self.assertIn('DecodeOutcome([]Answer)', output)

    def test_universal_13_native_declarations_and_metadata_are_generated(self):
        # the source is the registry of the form the migrator reads (the table of the tools, six cells a row): the last
        # revision before the grammar of 033.1 made it v2. `HEAD` is already v2 with a section of metadata, which is not
        # rows of tools: a migrator is given the form it migrates from.
        result = subprocess.run(['git', 'show', '62d3329^:src/thin_host/registry.md'],
                                cwd=ROOT, capture_output=True, check=True)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'registry.md'
            path.write_bytes(result.stdout)
            output = MIGRATE.migrate(path, ENCODER)
        self.assertEqual(output, (ROOT / 'src/thin_host/registry.md').read_text(encoding='utf-8'))
        rows = [line for line in output.splitlines() if line.startswith('| ') and not line.startswith('| name')]
        self.assertEqual(len(rows), 13)

    def test_requires_explicit_from1(self):
        ran = subprocess.run(['python', str(ROOT / 'tools/migrate-host-registry.py'),
                              str(ROOT / 'examples/registry.md')], capture_output=True)
        self.assertNotEqual(ran.returncode, 0)
        self.assertIn(b'--from1', ran.stderr)

    def test_no_partial_output_or_overwrite_on_invalid_type(self):
        source = ('| name | parameters | result | class | reads | writes |\n'
                  '|---|---|---|---|---|---|\n'
                  '| invalid | p: Unknown | text | pure | — | — |\n')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'registry.md'
            path.write_text(source, encoding='utf-8')
            ran = subprocess.run(['python', str(ROOT / 'tools/migrate-host-registry.py'),
                                  '--from1', str(path), '--output', str(path)], capture_output=True)
            self.assertNotEqual(ran.returncode, 0)
            self.assertEqual(ran.stdout, b'')
            self.assertEqual(path.read_text(encoding='utf-8'), source)


if __name__ == '__main__':
    unittest.main()
