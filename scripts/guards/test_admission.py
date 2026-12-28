"""Mutations of the pinned sources and the cross-project release report."""

import copy
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

scripts = Path(__file__).resolve().parents[1]
gate = runpy.run_path(str(scripts / 'check-admission-release.py'))
corpus = gate['admission']
files = gate['read_inputs'](scripts.parent / corpus.DIRECTORY)
expected = gate['expected_report'](files, '0.37')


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
            self.assertIn(b'alula_version: 0.37', data)
            for other in (b'0.35', b'0.36', b'0.37.0'):
                changed = {**files, name: data.replace(b'alula_version: 0.37', b'alula_version: ' + other)}
                self.assertEqual([p for p, _ in corpus.check_inputs(changed)], [name])
        pairs = (('choose.alula.md', 'flags.alula.md'), ('empty-full.alula.test.json', 'waiting-full.alula.test.json'))
        for first, second in pairs:
            swapped = {**files, first: files[second], second: files[first]}
            self.assertEqual(sorted(p for p, _ in corpus.check_inputs(swapped)), [first, second])
        self.assertEqual(gate['CORPUS_035'], '674e907c3923e6b4d1fd387d31b3cd33d48ca5dc')
        self.assertNotEqual(gate['CORPUS_035'], corpus.CORPUS)
        back = {**files, 'choose.alula.md': files['choose.alula.md'].replace(b'0.37', b'0.35')}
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

    def test_refusal_of_037_by_js(self):
        """The refusal of 0.37 is accepted only when the runner stops at the first source and the differing line is
        the header 0.37 against 0.35; a pass of the runner or a refusal of another reason fails the check."""
        diff = "+ '- alula_version: 0.37\\n' +\n-   '- alula_version: 0.35\\n' +"
        good = 'AssertionError [ERR_ASSERTION]: Admission source mismatch at choose.alula.md\n' + diff
        cases = [(good, 1, True), (good, 0, False),
                 ('AssertionError [ERR_ASSERTION]: Unexpected admission corpus', 1, False),
                 ('Admission source mismatch at flags.alula.md\n' + diff, 1, False),
                 ('Admission source mismatch at choose.alula.md\n+ language: en\n- language: ru', 1, False),
                 ('Admission source mismatch at choose.alula.md\n+ alula_version: 0.37\n+ alula_version: 0.37', 1, False),
                 ("Cannot find module", 1, False)]
        original = subprocess.run
        for out, code, accepted in cases:
            with self.subTest(out=out, code=code), tempfile.TemporaryDirectory() as tmp:
                js = Path(tmp)
                (js / 'scripts').mkdir()
                (js / 'scripts/verify-admission.mjs').write_text('', encoding='utf-8')

                class Proc:
                    returncode = code
                    stdout = ''
                    stderr = out
                subprocess.run = lambda *a, **k: Proc()
                try:
                    if accepted:
                        gate['js_refuses_037'](Path('.'), Path('.'), js)
                    else:
                        with self.assertRaises(ValueError):
                            gate['js_refuses_037'](Path('.'), Path('.'), js)
                finally:
                    subprocess.run = original
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                gate['js_refuses_037'](Path('.'), Path('.'), Path(tmp))

    def test_api_refusal_of_037(self):
        """The API is judged on the tree and its control: only a loader that takes 0.35 and refuses 0.37 by its
        version passes. A loader that takes both, one that takes neither, a refusal of another reason and a missing
        answer all fail."""
        judge = gate['classify_api']
        good = ('refused Unsupported: Unsupported Alula tree or value: kind and version', 2)
        control = ('accepted 0.35', 0)
        cases = [(good, control, True), (('accepted 0.37', 0), control, False), (good, good, False),
                 (('refused TypeError: backlog is not a datum', 2), control, False),
                 (('accepted 0.37', 0), ('accepted 0.37', 0), False), (good, ('accepted 0.35', 2), False),
                 (('', 1), control, False), (('refused Error: no such file', 2), control, False)]
        for actual, control, accepted in cases:
            with self.subTest(actual=actual, control=control):
                self.assertEqual(judge(actual, control) == '', accepted)

    def test_extra_sources(self):
        for path in ['choose.alula.json', 'old/flags.alula.txt', 'copy.alula.test.json']:
            self.assertTrue(corpus.is_input(path))
            self.assertEqual(list(corpus.check_inputs({**files, path: b'{}'})),
                             [(path, 'unexpected test or machine')])
        self.assertFalse(corpus.is_input('README.ru.md'))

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
