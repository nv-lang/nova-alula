"""Regression tests for the 0.35 source migration, including preview sources."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

api = runpy.run_path(str(Path(__file__).with_name('migrate-alula-235.py')))
rewrite = api['expression']
upgrade = api['migrate_md']
migrate = api['migrate']


class Syntax(unittest.TestCase):
    def test_declarations(self):
        old = 'alula_version: 0.34\n## Types: session\n~~~alula\n  type A enum B | C\n~~~\n## Функции\n~~~\nфункция ф() -> строка => "тип А"\n~~~\n## Tools\n~~~\nfn other\n~~~'
        new = old.replace('0.34', '0.35').replace('type A', 'A').replace('функция ф', 'ф')
        self.assertEqual(upgrade(old), new)
        self.assertEqual(upgrade(new), new)
        self.assertEqual(upgrade(old, True), new.replace('ф()', 'функция ф()'))

    def test_field_is_not_a_prefix(self):
        src = 'alula_version: 0.35\n## Types\n~~~\ntype T {\n  type str\n}\n~~~\n## Tools\n~~~\nfn(x str) -> str\n~~~'
        self.assertEqual(upgrade(src), src.replace('type T', 'T'))

    def test_nested(self):
        old = 'if xs.filter(|x| x > 1).any(|x| if x > 2 then { true } else { false }) && ok then { yes }'
        new = 'if xs.filter{|x| x > 1}.any{|x| if x > 2 { true } else { false }} && ok { yes }'
        self.assertEqual(rewrite(old), new)
        self.assertEqual(rewrite(new), new)

    def test_arguments(self):
        text = 'xs.fold(0, |m, x| m + x).dict(|x| text(x), |x| x)'
        self.assertEqual(rewrite(text), text)
        for name in api['methods']:
            self.assertEqual(rewrite(f'xs.{name}(|x| f(x))'), f'xs.{name}{{|x| f(x)}}')

    def test_strings(self):
        text = '"then { } xs.map(|x| x) ${if ok then { "yes" } else { "no" }}" // xs.map(|x| x)'
        self.assertEqual(rewrite(text), text.replace('ok then', 'ok'))

    def test_positions(self):
        old = r'''- alula_version: 0.35
if x then { prose }
- Инвариант: числа.все(|х| х > 0)
| Condition | Actions | To |
|---|---|---|
| xs.any(\|x\| x > 1) | if ok then { go() } | Done |
~~~
if flag
then { ok }
~~~
'''
        expected = old.replace('все(|х| х > 0)', 'все{|х| х > 0}').replace(
            r'any(\|x\| x > 1)', r'any{\|x\| x > 1}').replace('ok then', 'ok').replace('\nthen {','\n{')
        self.assertEqual(upgrade(old), expected)
        self.assertEqual(upgrade(expected), expected)
        self.assertEqual(upgrade(old, registry=True), old)

    def test_state_and_party_keys(self):
        for key in ('Набор', 'Set', 'Срок тишины', 'Idle term', 'Предел запросов',
                    'Request limit', 'При входе', 'On entry', 'При приёме', 'On accept'):
            with self.subTest(key=key):
                old = '- alula_version: 0.35\n- ' + key + r': ветви.фильтр(\|э\| э != "C" || открыт)'
                new = old.replace('фильтр(', 'фильтр{')[:-1] + '}'
                self.assertEqual(upgrade(old), new)
                self.assertEqual(upgrade(new), new)
        prose = '- alula_version: 0.35\n- Title: xs.filter(|x| x)'
        self.assertEqual(upgrade(prose), prose)

    def test_pair(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'x.alula.md'
            q = p.with_suffix('.json')
            raw = b'- alula_version: 0.35\r\n- Invariant: xs.any(|x| x)\r\n'
            p.write_bytes(raw)
            tree = dict(kind='machine', alula_version='0.35', revision=4, title='original')
            q.write_text(json.dumps(tree, indent=3))
            before = q.read_bytes()

            def compile_tree(args, check):
                Path(args[-1]).write_text(json.dumps(result))

            with patch('subprocess.run', compile_tree):
                result = dict(tree, title='other')
                for dry in (True, False):
                    with self.assertRaisesRegex(ValueError, 'title'):
                        migrate([folder], 'alula', dry)
                    self.assertEqual(p.read_bytes(), raw)
                result = tree
                migrate([folder], 'alula')
                self.assertEqual(q.read_bytes(), before)
                self.assertEqual(p.read_bytes(), raw.replace(b'(|x| x)', b'{|x| x}'))
                self.assertEqual(migrate([folder]), 0)


if __name__ == '__main__':
    unittest.main()
