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
    guard['check'](snapshot, lambda path, msg: failures.append((path, msg)))
    return failures


def refused(path, changed):
    """The mutation of `path` must be reported against `path` and, as a rule, only against it."""
    found = {p for p, _ in errors({**files, path: changed})}
    if found != {path} and found != {'README.md', 'src/alula_cli/help.nv', 'src/machine_manifest/artifact_v2.nv'}:
        raise AssertionError(f'{path}: reported {sorted(found)}')


class ReleaseGuard(unittest.TestCase):
    def test_retired_syntax(self):
        for path, suffix in [('spec/alula-spec.md', 'если х то { у }'),
                             ('spec/alula-spec.en.md', 'xs.filter(x => x)'),
                             ('spec/alula-spec-7-12.md', 'если х то { у }'),
                             ('spec/alula-spec-7-12.en.md', 'xs.filter(x => x)'),
                             ('examples/router.alula.md', '- Invariant: xs.any(|x| x)')]:
            refused(path, files[path] + '\n' + suffix + '\n')

    def test_release(self):
        self.assertEqual(errors(files), [])

    def test_mutations(self):
        """Every mutation was accepted by the guard before the fix and is refused after it."""
        table = 'src/machine_table/json.nv'
        lang = 'src/machine_text/lang.nv'
        cases = [
            # the read lists per surface
            (table, '"0.35", "0.36", "0.37", ALULA_VERSION', '"0.36", "0.37", ALULA_VERSION'),
            (table, '"0.32", "0.33",', '"0.33",'),
            (table, '=> ["2.25", "0.32", "0.33", "0.34", "0.35", "0.36", "0.37", ALULA_VERSION]', '=> [ALULA_VERSION]'),
            (lang, '"0.35", "0.36", "0.37", ALULA_VERSION', '"0.36", "0.37", ALULA_VERSION'),
            (lang, '"0.32", "0.33",', '"0.33",'),
            ('src/syntax/types.nv', 'version != "0.32" && ', ''),
            ('src/syntax/types.nv', ' && version != "0.33"', ''),
            ('src/syntax/types.nv', 'version != "0.35"', 'version != "0.36"'),
            ('src/machine_text/render_states.nv', ' && tree_version != "0.33"', ''),
            ('src/machine_text/render_states.nv', ' && tree_version != "0.32"', ''),
            ('src/machine_text/library.nv', ' && format != "0.33"', ''),
            ('src/machine_text/library.nv', ' && format != "0.32"', ''),
            ('src/machine/host.nv', ' && value != "0.33"', ''),
            ('src/alula_cli/commands.nv', ' && def.alula_version != "0.33"', ''),
            ('src/machine_manifest/artifact_v2.nv', ' && def.alula_version != "0.33"', ''),
            ('src/machine_text/jname.nv', 'format == "0.33" || ', ''),
            ('src/machine/schema/machine-2.schema.json', '["0.38", "0.37", "0.36", "0.35", "0.34", "0.33", "0.32"]', '["0.38", "0.37", "0.36", "0.35", "0.34", "0.33"]'),
            ('src/machine/schema/machine-2.schema.json', '["0.38", "0.37", "0.36", "0.35", "0.34", "0.33", "0.32"]', '["0.38", "0.37", "0.36", "0.34", "0.33", "0.32"]'),
            ('src/syntax/types.nv', ' && version != "0.34"', ''),
            ('src/machine_text/render_states.nv', ' && tree_version != "0.34"', ''),
            ('src/machine_text/library.nv', ' && format != "0.34"', ''),
            ('src/machine/host.nv', ' && value != "0.34"', ''),
            ('src/alula_cli/commands.nv', ' && def.alula_version != "0.34"', ''),
            ('src/machine_manifest/artifact_v2.nv', ' && def.alula_version != "0.34"', ''),
            ('src/machine_text/jname.nv', 'format == "0.34" || ', ''),
            (table, '"0.34", "0.35",', '"0.35",'),
            (lang, '"0.34", "0.35",', '"0.35",'),
            # 0.36 remains readable on every surface
            (table, ' "0.36",', ''),
            (lang, ' "0.36",', ''),
            ('src/syntax/types.nv', ' && version != "0.36"', ''),
            ('src/machine_text/render_states.nv', ' && tree_version != "0.36"', ''),
            ('src/machine_text/library.nv', ' && format != "0.36"', ''),
            ('src/machine/host.nv', ' && value != "0.36"', ''),
            ('src/alula_cli/commands.nv', ' && def.alula_version != "0.36"', ''),
            ('src/machine_manifest/artifact_v2.nv', ' && def.alula_version != "0.36"', ''),
            ('src/machine_text/jname.nv', 'format == "0.36" || ', ''),
            ('src/machine/schema/machine-2.schema.json', ' "0.36",', ''),
            # the former set
            ('README.md', 'nova-oracle-0.1.20-windows', 'nova-oracle-0.1.13-windows'),
            ('README.md', 'Nova Oracle [0.1.20]', 'Nova Oracle [0.1.13]'),
            ('README.md', 'releases/tag/oracle-v0.1.20', 'releases/tag/oracle-v0.1.13'),
            ('nova.toml', '0.39.0', '0.39.1'),
            ('src/alula_cli/help.nv', '0.39.0', '0.39.1'),
            ('README.md', 'version = "0.39.0"', 'version = "0.39.1"'),
            (table, 'ALULA_VERSION = "0.38"', 'ALULA_VERSION = "0.33"'),
            (table, '=> [ALULA_VERSION]', '=> ["0.33"]'),
            (table, ', ALULA_VERSION]', ']'),
            (lang, ', ALULA_VERSION]', ']'),
            # 0.35 is an older version now: a reader that drops it is refused
            ('src/syntax/types.nv', ' && version != "0.35"', ''),
            ('src/machine_text/render_states.nv', ' && tree_version != "0.35"', ''),
            ('src/machine_text/library.nv', ' && format != "0.35"', ''),
            ('src/machine/host.nv', ' && value != "0.35"', ''),
            ('src/alula_cli/commands.nv', ' && def.alula_version != "0.35"', ''),
            ('src/machine_manifest/artifact_v2.nv', ' && def.alula_version != "0.35"', ''),
            ('src/machine_text/jname.nv', 'format == "0.35" || ', ''),
            ('src/machine_text/library.nv', 'format != ALULA_VERSION', 'format != "0.35"'),
            ('src/machine_text/machine.nv', 'js(ALULA_VERSION)', 'js("0.33")'),
            ('src/machine_text/render_states.nv', 'alula_version: $' + '{ALULA_VERSION}', 'alula_version: 0.33'),
            ('src/machine_text/render_states.nv', 'tree_version != ALULA_VERSION', 'tree_version != "0.35"'),
            ('src/machine_text/jname.nv', 'format == ALULA_VERSION {', 'format == "0.35" {'),
            ('src/machine_manifest/artifact_v2.nv', '0.39.0', '0.39.1'),
            ('src/machine/host.nv', r'\nalula_version: 0.38', r'\nalula_version: 0.33'),
            # the sources out of the former set
            ('src/thin_host/registry.md', 'alula_version: 0.38', 'alula_version: 0.33'),
            ('src/machine/registry72_v2.fixture', 'alula_version: 0.38', 'alula_version: 0.33'),
            ('src/syntax/source.nv', 'parse_tree_type("int>=${text}", "0.38")', 'parse_tree_type("int>=${text}", "0.33")'),
            # the shipped kit must name the current version explicitly
            ('examples/echo.alula.json', '0.38', '0.33'),
            ('examples/echo.alula.json', '"alula_version":"0.38",', ''),
            ('examples/echo.alula.md', '0.38', '0.33'),
            ('examples/echo.alula.md', '- alula_version: 0.38\n', ''),
            ('spec/samples/agent-step.en.alula.md', '0.38', '0.33'),
            ('libs/pause.alula.md', '0.38', '0.33'),
            ('libs/pause.alula.md', 'ПричинаПаузы перечисление', 'тип ПричинаПаузы перечисление'),
            ('libs/cycle_arithmetic.en.alula.md', 'ceiling_reached(', 'fn ceiling_reached('),
            ('src/thin_host/registry.md', 'ExecResult {', 'type ExecResult {'),
            ('examples/service-ru/registry.md', 'ЗапросСервиса {', 'тип ЗапросСервиса {'),
        ]
        for suffix in ('', '.en'):
            spec = 'spec/alula-spec' + suffix + '.md'
            cases.extend([(spec, '0.38', '0.33'), (spec, '"0.38"', '"0.33"')])
        for path, old, new in cases:
            with self.subTest(path=path, old=old):
                self.assertIn(old, files[path])
                refused(path, files[path].replace(old, new, 1))

    def test_controls(self):
        """More older versions, history, revision and the wording of the README are free."""
        table = 'src/machine_table/json.nv'
        lang = 'src/machine_text/lang.nv'
        cases = [
            ('examples/echo.alula.md', 'revision: 1', 'revision: 87'),
            ('examples/echo.alula.json', '"revision":1', '"revision":87'),
            (table, '"2.25",', '"2.25", "0.31",'),
            (lang, '"2.25",', '"2.25", "0.31",'),
            ('src/syntax/types.nv', 'version != "0.32" && ', 'version != "0.31" && version != "0.32" && '),
            ('src/machine_text/library.nv', ' && format != "0.32"', ' && format != "0.32" && format != "0.31"'),
            ('src/machine_text/render_states.nv', ' && tree_version != "0.32"', ' && tree_version != "0.32" && tree_version != "0.31"'),
            ('src/machine/host.nv', ' && value != "0.33"', ' && value != "0.33" && value != "0.31"'),
            ('src/alula_cli/commands.nv', ' && def.alula_version != "0.33"', ' && def.alula_version != "0.33" && def.alula_version != "0.31"'),
            ('src/machine_text/jname.nv', 'format == "0.33" || ', 'format == "0.33" || format == "0.26" || '),
            ('src/machine/schema/machine-2.schema.json', '"0.32"]', '"0.32", "0.31"]'),
            ('README.md', 'Load the Nova Oracle [0.1.20]', 'Load Nova Oracle 0.1.20 first'),
            ('README.md', 'Alula 0.39.0 targets Nova Oracle 0.1.20 with Clang.', 'Alula 0.39.0 is built with Clang of Nova Oracle 0.1.20.'),
            ('README.md', 'Alula 0.39.0 targets Nova Oracle 0.1.20 with Clang.', 'Alula 0.39.0 works against Nova Oracle 0.1.20 and Clang.'),
            ('README.md', 'C:/work/nova/nova-oracle-0.1.20-windows-x86_64/setup-env.ps1', 'D:/sdk/nova-oracle-0.1.20-linux-x86_64/setup-env.ps1'),
        ]
        for path, old, new in cases:
            with self.subTest(path=path, old=old):
                self.assertEqual(files[path].count(old), 1, old)
                self.assertEqual(errors({**files, path: files[path].replace(old, new, 1)}), [])
        # The history is out of the set; a tree of a user (any folder outside the kit) is not judged.
        self.assertEqual(guard['relevant']('spec/alula-changelog.md'), False)
        self.assertEqual(guard['relevant']('src/machine_text/v227_test.nv'), False)
        self.assertEqual(guard['relevant']('src/machine/registry72_v1.fixture'), False)
        for path in ('tests/user/echo.alula.md', 'src/alula_cli/echo.alula.json'):
            self.assertEqual(guard['relevant'](path), False)

    def test_readme_history_and_missing_build_version(self):
        doc = files['README.md']
        history = '\n## History\nAlula 0.32.0 used Nova Oracle 0.1.13.\n'
        self.assertEqual(errors({**files, 'README.md': doc + history}), [])
        refused('README.md', doc.replace('Nova Oracle [0.1.20]', 'the environment'))

    def test_oracle_pin(self):
        """The Oracle of the release is pinned once in oracle.pin: a current instruction that names another release,
        a link to another tag and the pin alone are refused; prose that tells the history is free."""
        doc = files['README.md']
        link = 'Load the Nova Oracle [0.1.20](https://github.com/nv-lang/nova/releases/tag/oracle-v0.1.20)'
        self.assertIn(link, doc)
        refused('README.md', doc.replace(link, 'Load the [Nova Oracle 0.1.20](https://github.com/nv-lang/nova/releases/tag/oracle-v0.1.13)'))
        refused('README.md', doc.replace('0.1.20', '0.1.13'))
        self.assertEqual({p for p, _ in errors({**files, 'oracle.pin': '0.1.13\n'})}, {'README.md'})
        self.assertEqual({p for p, _ in errors({**files, 'oracle.pin': 'latest\n'})}, {'oracle.pin'})
        for bad in ('', '0.1', 'v0.1.20\n', '0.1.20 rc11\n'):
            self.assertEqual({p for p, _ in errors({**files, 'oracle.pin': bad})}, {'oracle.pin'})
        refused('scripts/build-alula.ps1', files['scripts/build-alula.ps1'].replace('oracle.pin', 'oracle.txt'))
        command = '# Load the Nova Oracle environment first: "Build and check" in the root README.md (the version is pinned in oracle.pin)'
        for path in ('examples/README.md', 'src/alula_cli/README.md', 'src/machine/README.md', 'src/machine_text/README.md'):
            with self.subTest(path=path):
                self.assertIn(command, files[path])
                self.assertNotIn('setup-env.ps1\n', files[path].replace(command, ''))
                refused(path, files[path].replace(command, '. C:/work/nova/nova-oracle-0.1.18-windows-x86_64/setup-env.ps1'))
                refused(path, files[path] + '\n## Run the tests (Windows, Nova Oracle 0.1.0)\n')
                refused(path, files[path] + '\ngh release download oracle-v0.1.18 -R nv-lang/nova\n')
                self.assertEqual(errors({**files, path: files[path] + '\nThe engine was built by Nova Oracle 0.1.0 in task 091; 0.1.20 RC11 was tried too.\n'}), [])
        # the notes of the survey and the documents of tasks are history
        self.assertEqual(guard['relevant']('spikes/env/README.md'), False)
        self.assertEqual(guard['relevant']('docs/history.md'), False)
        self.assertEqual(guard['relevant']('src/host/README.md'), True)

    def test_broken_bytes(self):
        """A file that is not UTF-8 is reported by its path, not by a traceback."""
        class Entry:
            def __init__(self, path):
                self.path = path
        class Source:
            def entries(self):
                return [Entry(p) for p in files]
            def read(self, entry):
                return b'\xff\xfe alula_version' if entry.path == 'examples/echo.alula.md' else files[entry.path].encode()
        found = []
        outcome = guard['judge'](Source(), None, type('Rep', (), {'add': staticmethod(lambda p, line, rule, msg: found.append(p))})())
        self.assertEqual(found, ['examples/echo.alula.md'])
        self.assertEqual(outcome.count, len(files) - 1)


if __name__ == '__main__':
    unittest.main()
