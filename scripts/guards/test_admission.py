"""Mutations of the pinned sources and the cross-project release report."""

import copy
import json
from pathlib import Path
import runpy
import unittest

scripts = Path(__file__).resolve().parents[1]
gate = runpy.run_path(str(scripts / 'check-admission-release.py'))
corpus = gate['admission']
files = gate['read_inputs'](scripts.parent / corpus.DIRECTORY)
expected = gate['expected_report'](files, '0.35')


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
