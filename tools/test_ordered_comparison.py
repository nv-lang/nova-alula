"""Run with python tools/test_ordered_comparison.py /path/to/alula."""
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CLI = Path(sys.argv[1]).resolve()
ECHO = (ROOT / 'examples/echo.alula.md').read_text(encoding='utf8')
JOURNAL = ROOT / 'examples/journal.md'
# the version the compiled tree must carry is the one the example declares in its own header: the example moves with the kit
VERSION = re.search(r'^- alula_version: (\S+)$', ECHO, re.M).group(1)
ERROR = 'ordered comparison requires two int or two f64 operands'
count = 0


def check(path, source, valid):
    global count
    path.write_text(source, encoding='utf8')
    for command in ('check', 'compile'):
        run = subprocess.run([CLI, command, path, '--journal', JOURNAL],
                             capture_output=True, encoding='utf8')
        if valid:
            assert run.returncode == 0, (command, run.stderr)
            if command == 'compile':
                assert json.loads(run.stdout)['alula_version'] == VERSION
        else:
            assert run.returncode != 0 and ERROR in run.stderr, (command, run.returncode, run.stderr)
        count += 1


with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / 'echo.alula.md'
    for op in ['<', '<=', '>', '>=', '==', '!=']:
        expr = 'if word == last { word } else { if word ' + op + ' last { last } else { word } }'
        check(path, ECHO.replace('last = word', 'last = ' + expr), op in ('==', '!='))
    for cond, valid in [('messages < 3', True), ('1.5 >= 0.25', True),
                        ('1 < 2.5', False), ('true >= false', False),
                        ('"2026-12-22" < "2026-12-23"', False)]:
        check(path, ECHO.replace('last = word', 'last = if ' + cond + ' { word } else { last }'), valid)
    for kind, valid in [('str', False), ('int', True)]:
        typ = 'Snapshot { due ' + kind + ', today ' + kind + ' }'
        source = ECHO.replace('## Data', '## Types\n\n~~~\n' + typ + '\n~~~\n\n## Data')
        source = source.replace('~~~', chr(96) * 3).replace('content str', 'content Snapshot')
        source = source.replace('text: word', 'text: last').replace('last = word',
            'last = if word.due < word.today { "late" } else { "ok" }')
        check(path, source, valid)
print(f'{count} CLI checks passed')
