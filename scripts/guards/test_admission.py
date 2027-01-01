"""Mutations of the pinned sources and the cross-project release report."""

import copy
import json
from pathlib import Path
import runpy
import os
from unittest.mock import patch
import tempfile
import unittest

scripts = Path(__file__).resolve().parents[1]
gate = runpy.run_path(str(scripts / 'check-admission-release.py'))
corpus = gate['admission']
files = gate['read_inputs'](scripts.parent / corpus.DIRECTORY)
expected = gate['expected_report'](files, '0.38')


class Admission(unittest.TestCase):
    def test_inputs(self):
        crlf = {name: data.replace(b'\n', b'\r\n') for name, data in files.items()}
        self.assertEqual(list(corpus.check_inputs(crlf)), [])
        for name in files:
            with self.subTest(name=name):
                missing = files.copy()
                del missing[name]
                self.assertEqual(list(corpus.check_inputs(missing)), [(name, 'missing input')])
                changed = {**files, name: files[name] + b' '}
                self.assertEqual([p for p, _ in corpus.check_inputs(changed)], [name])

    def test_version_and_swap_of_inputs(self):
        """A header of another version and an input replaced by its neighbour do not pass for the pinned corpus."""
        headers = {name: data for name, data in files.items() if name.endswith('.alula.md')}
        self.assertEqual(sorted(headers), ['choose.alula.md', 'flags.alula.md'])
        for name, data in headers.items():
            self.assertIn(b'alula_version: 0.38', data)
            for other in (b'0.35', b'0.36', b'0.38.0'):
                changed = {**files, name: data.replace(b'alula_version: 0.38', b'alula_version: ' + other)}
                self.assertEqual([p for p, _ in corpus.check_inputs(changed)], [name])
        pairs = (('choose.alula.md', 'flags.alula.md'), ('empty-full.alula.test.json', 'waiting-full.alula.test.json'))
        for first, second in pairs:
            swapped = {**files, first: files[second], second: files[first]}
            self.assertEqual(sorted(p for p, _ in corpus.check_inputs(swapped)), [first, second])
        self.assertEqual(gate['CORPUS_035'], '674e907c3923e6b4d1fd387d31b3cd33d48ca5dc')
        self.assertNotEqual(gate['CORPUS_035'], corpus.CORPUS)
        back = {**files, 'choose.alula.md': files['choose.alula.md'].replace(b'0.38', b'0.35')}
        self.assertEqual(list(corpus.check_inputs(back)), [('choose.alula.md', 'differs from Admission 2967b25f18')])
        self.assertEqual([p for p, _ in corpus.check_inputs(back, corpus.DIGESTS_035)], ['flags.alula.md'])
        self.assertTrue(list(corpus.check_inputs(files, corpus.DIGESTS_035)))

    def test_archive_of_the_corpus_of_035(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = gate['archive'](gate['CORPUS_035'], Path(tmp) / 'src')
            old = gate['read_inputs'](source / corpus.DIRECTORY, corpus.DIGESTS_035)
            self.assertEqual(gate['expected_report'](old, '0.35')['alula_version'], '0.35')
            for name in ('choose.alula.md', 'flags.alula.md'):
                self.assertIn(b'alula_version: 0.35', old[name])
                self.assertNotEqual(old[name], files[name])
            with self.assertRaises(ValueError):
                gate['archive']('0' * 40, Path(tmp) / 'none')

    def test_cli_profiles(self):
        for version, key in [('0.40.0', 'ALULA_CLI_040'), ('0.35.3', 'ALULA_CLI_0353')]:
            with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, ALULA_CLI='wrong',
                    ALULA_CLI_0353='wrong', ALULA_CLI_040='wrong'):
                js = Path(tmp)
                cli = js / 'cli'
                with self.assertRaises(ValueError):
                    gate['js_report'](cli, js, js, version)
                runner = js / 'scripts/verify-admission.mjs'
                runner.parent.mkdir()
                runner.touch()
                with patch('subprocess.run') as call:
                    call.return_value.returncode = 0
                    call.return_value.stdout = 'report'
                    self.assertEqual(gate['js_report'](cli, js, js, version), 'report')
                    self.assertEqual(call.call_args.args[0], ['node', runner, version])
                    env = call.call_args.kwargs['env']
                    self.assertEqual(env['ALULA_SRC'], str(js))
                    self.assertEqual({k: v for k, v in env.items() if k.startswith('ALULA_CLI')}, {key: str(cli)})
                    call.return_value.returncode = 1
                    call.return_value.stderr = 'refused'
                    with self.assertRaises(ValueError):
                        gate['js_report'](cli, js, js, version)

    def test_cli_and_corpus_are_distinct(self):
        old = dict(expected, cliVersion='0.35.3', cliTag='376f4f32983734ec8a07e331646941a56b81de24',
                   corpus=gate['CORPUS_035'], alula_version='0.35')
        for change in (dict(cliVersion='0.35.0'), dict(cliTag=old['corpus']), dict(corpus=old['cliTag'])):
            with self.assertRaises(ValueError):
                gate['check_report'](json.dumps(dict(old, **change)), old)

    def test_report(self):
        rows = expected['decisions']
        self.assertEqual({(d['backlog'], d['capacity']) for d in rows},
                         {(b, c) for b in ('Empty', 'Waiting') for c in ('Full', 'Available')})
        check = gate['check_report']
        check(json.dumps(dict(expected, decisions=rows[::-1])), expected)
        for key, wrong in [('profile', 'alula/session/1'), ('alula_version', '0.34'),
                           ('revision', True), ('machine', 'Other'), ('corpus', 'HEAD'),
                           ('native', {'passed': 5, 'total': 5}), ('skipped', 1),
                           ('decisions', rows[:-1]), ('decisions', rows[:-1] + [rows[0]]),
                           ('refusals', {}), ('splitAdmission', {'js': 'Reserve', 'native': 'Reserve'})]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                check(json.dumps({**expected, key: wrong}), expected)
        for key, wrong in [('row', True), ('end', 'NoSlot'), ('result', {'$variant': 'Other', 'name': 'Idle'})]:
            changed = copy.deepcopy(expected)
            changed['decisions'][0][key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError):
                check(json.dumps(changed), expected)

    def test_empty_skipped_and_ambiguous_reports(self):
        good = json.dumps(expected)
        for text in ['', 'SKIP', '{}', good + '\n' + good, json.dumps(expected, indent=2), '{"revision":2,' + good[1:]]:
            with self.assertRaises(ValueError):
                gate['check_report'](text, expected)


if __name__ == '__main__':
    unittest.main()
