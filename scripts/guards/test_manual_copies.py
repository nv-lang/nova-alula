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
    return [number for number, _, _ in judge(text)]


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

    def test_a_ready_buffer_and_a_copy_by_index(self):
        """The two forms of the review of 46dc12e: a loop that fills a `mut` parameter, and a `while` by index."""
        ready = 'fn extend(mut dst []int, src []int) -> () {\n    for x in src { dst.push(x) }\n}\n'
        self.assertEqual(lines(ready), [2])
        by_index = ('fn copy(src []int) -> []int {\n    mut out = []int.new()\n    mut i = 0\n'
                    '    while i < src.len() {\n        out.push(src[i])\n        i += 1\n    }\n    out\n}\n')
        self.assertEqual(lines(by_index), [4])
        one_line = 'fn copy(src []int) -> []int {\n    mut out = []int.new()\n    mut i = 0\n    while i < src.len() { out.push(src[i]); i += 1 }\n    out\n}\n'
        # the two statements of the body on one line are not the shape of four lines; the push is seen by the rule of one line
        self.assertEqual(len(lines(one_line)), 1)
        # a transformation, another index, or a list that is not a parameter pass
        self.assertEqual(lines('fn f(mut dst []int, src []int) -> () {\n    for x in src { dst.push(x + 1) }\n}\n'), [])
        # a list made above in the body or a parameter without `mut` is a ready buffer too (the compiler says if it cannot be changed)
        self.assertEqual(lines('fn f(dst []int, src []int) -> () {\n    for x in src { dst.push(x) }\n}\n'), [2])
        made = 'fn f(src []int) -> () {\n    mut out = []int.new()\n    out.push(1)\n    for x in src { out.push(x) }\n}\n'
        self.assertEqual(lines(made), [4])
        three = 'fn f(mut dst []int, src []int) -> () {\n    for x in src {\n        dst.push(x)\n    }\n}\n'
        self.assertEqual(lines(three), [2])
        # a `while` that pushes something else is not a copy
        self.assertEqual(lines('    while i < src.len() {\n        out.push(src[i] * 2)\n        i += 1\n    }\n'), [])
        # the mark with a reason above the form
        marked = 'fn extend(mut dst []int, src []int) -> () {\n    // copy-by-hand: a sample of the test\n    for x in src { dst.push(x) }\n}\n'
        self.assertEqual(lines(marked), [])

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
                self.assertIn(i + 1, [number for number, _, _ in judge(without)], path)
        # a mark is allowed with a reason; today the tree has none (the 18 copies of a split iterator are `collect()`)
        self.assertGreaterEqual(marked, 0)


if __name__ == '__main__':
    unittest.main()
