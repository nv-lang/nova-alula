"""Check native Admission and optional Alula.js parity on the current or historical corpus."""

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
from machine_version import machine_version

CORPUS_035 = admission.CORPUS_035
TAG_0353 = '376f4f32983734ec8a07e331646941a56b81de24'


def read_inputs(folder, digests=None):
    files = admission.read_folder(folder)
    errors = [f'{name}: {msg}' for name, msg in admission.check_inputs(files, digests)]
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


def native(cli, source, package, digests=None):
    """The native check of the exact eight inputs of `source`: the version of the CLI and 6 of 6 tests."""
    files = read_inputs(source / admission.DIRECTORY, digests)
    version = machine_version(package)
    actual = run([cli, '--version'], source)
    if actual != f'alula {package} (Алула {version})':
        raise ValueError(f'expected alula {package} (Алула {version}), got {actual!r}')
    output = run([cli, 'test', admission.DIRECTORY, '-v'], source)
    names = sorted(f'ok {admission.DIRECTORY}/{p}' for p in files if p.endswith('.test.json'))
    lines = output.replace('\\', '/').splitlines()
    if sorted(lines[:-1]) != names or lines[-1:] != ['6 of 6 tests passed']:
        raise ValueError(f'incomplete native Admission run\n{output}')
    return files


def js_report(cli, source, js, package):
    runner = js / 'scripts/verify-admission.mjs'
    if not runner.is_file():
        raise ValueError(f'missing Alula.js release check: {runner}')
    key = {'0.40.0': 'ALULA_CLI_040', '0.35.3': 'ALULA_CLI_0353'}[package]
    env = {k: v for k, v in os.environ.items() if not k.startswith('ALULA_CLI')}
    env.update(ALULA_SRC=str(source))
    env[key] = str(cli)
    return run(['node', runner, package], js, env)


def archive(commit, folder):
    """The corpus of an earlier commit of this repository, read out of git into an empty folder."""
    if subprocess.run(['git', 'cat-file', '-e', f'{commit}:examples/admission'], cwd=ROOT, capture_output=True).returncode:
        raise ValueError(f'{commit} is not a commit of this repository with examples/admission')
    folder.mkdir(parents=True, exist_ok=False)
    data = subprocess.run(['git', 'archive', commit, 'examples/admission'], cwd=ROOT, capture_output=True, check=True).stdout
    subprocess.run(['tar', '-x', '-C', str(folder)], input=data, check=True)
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--alula', type=Path, required=True, help='native release CLI')
    parser.add_argument('--alula-js', type=Path, help='Alula.js checkout (with src/index.mjs): requires the matching verify-admission profile')
    parser.add_argument('--corpus-035', action='store_true',
                        help='the cross-environment run on the corpus of 0.35: needs git with the v0.35.3 commit (a '
                             'plain source archive without it fails), the CLI of 0.35.3 and Alula.js')
    parser.add_argument('--alula-035', type=Path, help='the native CLI of 0.35.3 for --corpus-035')
    parser.add_argument('--corpus-commit', default=CORPUS_035, choices=[CORPUS_035], help='the historical corpus ID in the JS report')
    args = parser.parse_args()
    try:
        cli = args.alula.resolve(strict=True)
        package = tomllib.loads((ROOT / 'nova.toml').read_text(encoding='utf-8'))['package']['version']
        version = machine_version(package)
        if not args.corpus_035:
            files = native(cli, ROOT, package)
            print(f'native {version}: PASS, 6 of 6 on the exact eight inputs (corpus {admission.CORPUS[:10]})')
            if args.alula_js is None:
                print('cross-environment: NOT RUN (pass --alula-js)')
                return 0
            report = js_report(cli, ROOT, args.alula_js.resolve(strict=True), package)
            expected = expected_report(files, version)
            expected.update(corpus='0261e48beb5b87afe04dc3f2f96348b4c718c6bc', cliVersion=package)
            check_report(report, expected)
            print(f'cross-environment {version}: PASS, native {package} and Alula.js')
            print(report)
            return 0
        if not args.alula_035 or not args.alula_js:
            raise ValueError('--corpus-035 needs --alula-035 and --alula-js')
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            # The published tag carries the same eight pinned inputs. The
            # historical corpus commit need not be reachable in a fresh clone.
            source = archive(TAG_0353, Path(tmp) / 'src')
            package_035 = run([args.alula_035.resolve(strict=True), '--version'], ROOT).split()[1]
            if package_035 != '0.35.3':
                raise ValueError(f'the CLI of the corpus of 0.35 is {package_035}, expected 0.35.3')
            files = native(args.alula_035.resolve(strict=True), source, package_035, admission.DIGESTS_035)
            if any(b'alula_version: 0.35' not in files[name] for name in ('choose.alula.md', 'flags.alula.md')):
                raise ValueError('the archived corpus is not the corpus of 0.35')
            report = js_report(args.alula_035.resolve(strict=True), source, args.alula_js.resolve(strict=True), package_035)
            expected = expected_report(files, version='0.35')
            expected.update(corpus=CORPUS_035, cliVersion=package_035,
                            cliTag=TAG_0353)
            check_report(report, expected)
            print(f'cross-environment 0.35: PASS, native {package_035} and Alula.js on the corpus of {args.corpus_commit[:10]}')
            print(report)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print(f'FAIL Admission: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
