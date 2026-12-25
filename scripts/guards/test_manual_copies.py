"""The guard of manual copies: mutations in memory, the tree as the control."""
from pathlib import Path
import runpy
import subprocess
import unittest

root = Path(__file__).resolve().parents[2]
guard = runpy.run_path(str(Path(__file__).with_name('check-manual-copies.py')))
judge = guard['judge_text']
paths = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root).decode().split('\0')


def lines(text):
    return [number for number, _ in judge(text)]


class ManualCopies(unittest.TestCase):
    def test_the_shape_is_refused(self):
        one = 'fn f(xs []int) -> []int {\n    mut out = []int.new()\n    for x in xs { out.push(x) }\n    out\n}\n'
        self.assertEqual(lines(one), [2])
        # the body on lines of its own
        three = 'fn f(xs []int) -> []int {\n    mut out = []int.new()\n    for x in xs {\n        out.push(x)\n    }\n    out\n}\n'
        self.assertEqual(lines(three), [2])
        # a field of a record and a path: still a copy
        self.assertEqual(lines(one.replace('for x in xs', 'for x in self.table.globals')), [2])

    def test_what_is_not_a_copy_passes(self):
        passing = [
            # the copy by clone
            '    mut out = xs.clone()\n',
            # a transformation, not a copy
            '    mut out = []int.new()\n    for x in xs { out.push(x + 1) }\n',
            '    mut out = []int.new()\n    for x in xs { out.push(x); out.push(x) }\n',
            # the loop fills another list
            '    mut out = []int.new()\n    for x in xs { ys.push(x) }\n',
            # a new list without a loop
            '    mut out = []int.new()\n    out.push(1)\n',
            # the loop body is more than the push
            '    mut out = []int.new()\n    for x in xs {\n        out.push(x)\n        out.push(x)\n    }\n',
            # a string and a comment that mention the shape
            '    ro text = "mut out = []int.new()\\n    for x in xs { out.push(x) }"\n',
            '    // mut out = []int.new()\n    // for x in xs { out.push(x) }\n',
        ]
        for text in passing:
            with self.subTest(text=text):
                self.assertEqual(lines(text), [])

    def test_the_mark_needs_a_reason_and_the_place_above(self):
        marked = '    // copy-by-hand: the source is a split iterator, not a list (it has no `clone`)\n' \
                 '    mut out = []str.new()\n    for p in parts { out.push(p) }\n'
        self.assertEqual(lines(marked), [])
        # the mark without a reason is no mark
        self.assertEqual(lines(marked.replace('copy-by-hand: the source is a split iterator, not a list (it has no `clone`)', 'copy-by-hand:')), [2])
        # the mark two lines above with a comment between is no mark
        self.assertEqual(lines(marked.replace('\n    mut', '\n    // another note\n    mut')), [3])
        # a blank line between the mark and the pair does not lose the mark
        self.assertEqual(lines(marked.replace('\n    mut', '\n\n    mut')), [])

    def test_the_tree(self):
        for path in paths:
            if not path.endswith('.nv') or not path.startswith(guard['ROOTS']):
                continue
            with self.subTest(path=path):
                self.assertEqual(lines((root / path).read_text(encoding='utf-8-sig')), [])
        # every mark of the tree names a reason and stands above a copy the guard would refuse without it
        marked = 0
        for path in paths:
            if not path.endswith('.nv') or not path.startswith(guard['ROOTS']):
                continue
            text_lines = (root / path).read_text(encoding='utf-8-sig').split('\n')
            for i, line in enumerate(text_lines):
                if 'copy-by-hand:' not in line:
                    continue
                marked += 1
                without = '\n'.join(text_lines[:i] + text_lines[i + 1:])
                self.assertIn(i + 1, [number for number, _ in judge(without)], path)
        self.assertGreater(marked, 0)


if __name__ == '__main__':
    unittest.main()
