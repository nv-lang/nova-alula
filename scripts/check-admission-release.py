"""Mandatory native + Alula.js Admission check for a release. No build or publication."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'scripts/guards/lib'))
import admission


def read_inputs(folder):
    files = admission.read_folder(folder)
    errors = [f'{name}: {msg}' for name, msg in admission.check_inputs(files)]
    if errors:
        raise ValueError('\n'.join(errors))
    return files


def expected_report(files, version):
    def step(name):
        return json.loads(files[name + '.alula.test.json'])['steps'][-1]

    def answer(last):
        return json.loads(last['expect']['outcome'].removeprefix('answer:'))

    # Row numbers are assertions about this fork. Native tests expose the end
    # and the typed result, not a trace of which row fired.
    rows = {'NoWork': 1, 'NoSlot': 2, 'TryReserve': 3}
    decisions = []
    for name in ('empty-available', 'empty-full', 'waiting-available', 'waiting-full'):
        last = step(name)
        facts = last['event']['input']
        end = last['expect']['state']
        decisions.append(dict(backlog=facts['backlog']['name'], capacity=facts['capacity']['name'],
                              row=rows[end], end=end, result=answer(last)))
    missing = step('missing-capacity')['expect']['outcome']
    split = answer(step('mixed-observations'))['name']
    return dict(profile='alula/decision/1', machine='Admission', revision=1,
                alula_version=version, corpus=admission.CORPUS, decisions=decisions,
                refusals=dict(missingCapacity=dict(js='TypeError', native=missing),
                              extra=dict(js='TypeError', native=answer(step('waiting-full'))['name'])),
                splitAdmission=dict(js='unsupported', native=split),
                native=dict(passed=6, total=6))


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate JSON key in the JS report')
    return result


def check_report(output, expected):
    if len(output.splitlines()) != 1:
        raise ValueError('expected one line of JSON from the JS check')
    report = json.loads(output, object_pairs_hook=unique_fields)
    if not isinstance(report, dict) or report.keys() != expected.keys():
        raise ValueError('unexpected or missing JS report fields')

    # Strict JSON equality distinguishes true from 1. Compare all four rows
    # independent of their order and keep duplicates visible.
    def canonical(value):
        return json.dumps(value, sort_keys=True, allow_nan=False)

    for key, wanted in expected.items():
        actual = report[key]
        if key == 'decisions' and isinstance(actual, list):
            equal = sorted(map(canonical, actual)) == sorted(map(canonical, wanted))
        else:
            equal = canonical(actual) == canonical(wanted)
        if not equal:
            raise ValueError(f'JS report mismatch at {key}: {report[key]!r}')


def run(command, cwd, env=None):
    proc = subprocess.run(command, cwd=cwd, env=env, timeout=150, capture_output=True,
                          encoding='utf-8', errors='replace')
    if proc.returncode:
        raise ValueError(f'{command[0]} exited with {proc.returncode}\n{proc.stderr}{proc.stdout}')
    return proc.stdout.strip()


def verify(cli, js):
    runner = js / 'scripts/verify-admission.mjs'
    if not runner.is_file():
        raise ValueError(f'missing Alula.js release check: {runner}')
    files = read_inputs(ROOT / admission.DIRECTORY)
    package = tomllib.loads((ROOT / 'nova.toml').read_text(encoding='utf-8'))['package']['version']
    version = package.rsplit('.', 1)[0]
    actual = run([cli, '--version'], ROOT)
    if actual != f'alula {package} (Алула {version})':
        raise ValueError(f'expected alula {package} (Алула {version}), got {actual!r}')
    output = run([cli, 'test', admission.DIRECTORY, '-v'], ROOT)
    names = sorted(f'ok {admission.DIRECTORY}/{p}' for p in files if p.endswith('.test.json'))
    lines = output.replace('\\', '/').splitlines()
    if sorted(lines[:-1]) != names or lines[-1:] != ['6 of 6 tests passed']:
        raise ValueError(f'incomplete native Admission run\n{output}')
    env = dict(os.environ, ALULA_SRC=str(ROOT), ALULA_CLI=str(cli))
    report = run(['node', runner], js, env)
    check_report(report, expected_report(files, version))
    print(report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--alula', type=Path, required=True, help='native release CLI')
    parser.add_argument('--alula-js', type=Path, required=True, help='Alula.js checkout or source archive')
    args = parser.parse_args()
    try:
        verify(args.alula.resolve(strict=True), args.alula_js.resolve(strict=True))
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f'FAIL Admission: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
