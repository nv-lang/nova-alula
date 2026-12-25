"""Admission check for a release. No build or publication.

0.36 is checked natively on the exact eight inputs of the pinned corpus; Alula.js does not read 0.36, and its
refusal is checked as such (--alula-js). The cross-environment run is made on the corpus of 0.35 read out of git,
with the CLI of 0.35.3 and Alula.js (--corpus-035). A native pass alone is never reported as a cross-environment pass.
"""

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

CORPUS_035 = admission.CORPUS_035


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
    version = package.rsplit('.', 1)[0]
    actual = run([cli, '--version'], source)
    if actual != f'alula {package} (Алула {version})':
        raise ValueError(f'expected alula {package} (Алула {version}), got {actual!r}')
    output = run([cli, 'test', admission.DIRECTORY, '-v'], source)
    names = sorted(f'ok {admission.DIRECTORY}/{p}' for p in files if p.endswith('.test.json'))
    lines = output.replace('\\', '/').splitlines()
    if sorted(lines[:-1]) != names or lines[-1:] != ['6 of 6 tests passed']:
        raise ValueError(f'incomplete native Admission run\n{output}')
    return files


def js_report(cli, source, js):
    runner = js / 'scripts/verify-admission.mjs'
    if not runner.is_file():
        raise ValueError(f'missing Alula.js release check: {runner}')
    env = dict(os.environ, ALULA_SRC=str(source), ALULA_CLI=str(cli))
    return run(['node', runner], js, env)


def js_refuses_036(cli, source, js):
    """Alula.js does not read 0.36: its check must refuse BECAUSE the corpus carries the 0.36 header, not for
    another reason (a missing module, a wrong count of inputs). Any other outcome is a failure of this check."""
    runner = js / 'scripts/verify-admission.mjs'
    if not runner.is_file():
        raise ValueError(f'missing Alula.js release check: {runner}')
    proc = subprocess.run(['node', runner], cwd=js, env=dict(os.environ, ALULA_SRC=str(source), ALULA_CLI=str(cli)),
                          timeout=150, capture_output=True, encoding='utf-8', errors='replace')
    out = proc.stdout + proc.stderr
    if proc.returncode == 0:
        raise ValueError('Alula.js accepted the corpus of 0.36: the limitation recorded for the release is out of date, '
                         'make the cross-environment check of 0.36 instead')
    # The runner stops at the first differing source (`choose.alula.md`, the first of the eight) and prints the
    # difference: the refusal is about the version when the differing line is the header 0.36 against 0.35.
    if 'Admission source mismatch at choose.alula.md' not in out:
        raise ValueError(f'Alula.js refused for a reason other than the version 0.36 of the corpus:\n{out[-1500:]}')
    header = [line for line in out.splitlines() if 'alula_version:' in line and line.lstrip().startswith(('+', '-'))]
    if sorted(line.lstrip()[:1] for line in header) != ['+', '-'] or \
            not any(line.startswith('+') and 'alula_version: 0.36' in line for line in header) or \
            not any(line.startswith('-') and 'alula_version: 0.35' in line for line in header):
        raise ValueError(f'Alula.js refuses the corpus, but not at the header 0.36:\n{out[-1500:]}')
    return f'the runner stops at choose.alula.md, the header 0.36 against 0.35'


def api_outcome(js, tree):
    """`refused <Error name>: <message>` or `accepted <version>`: the load of one compiled machine through the API of
    the Alula.js checkout (scripts/admission-load.mjs). A missing API is a failure of the check, not a refusal."""
    proc = subprocess.run(['node', str(ROOT / 'scripts/admission-load.mjs'), str(js), str(tree)], cwd=ROOT,
                          capture_output=True, encoding='utf-8', errors='replace', timeout=120)
    out = ' '.join(proc.stdout.split())
    if proc.returncode not in (0, 2) or not out.startswith(('accepted ', 'refused ')):
        raise ValueError(f'the Alula.js API did not answer for {tree.name}:\n{(proc.stdout + proc.stderr)[-1500:]}')
    return out, proc.returncode


def classify_api(actual, control):
    """Judge the API on the tree of 0.36 against its control: the same tree with the single version 0.35.
    The refusal of 0.36 counts only when the control is accepted as 0.35 and the refusal names the version;
    a loader that takes both versions, one that takes neither, and one that refuses for another reason all fail."""
    if control[0] != 'accepted 0.35' or control[1] != 0:
        return f'the control tree with the version 0.35 is not accepted by the API: {control[0]!r}'
    if actual[1] == 0:
        return f'the API accepts the tree of 0.36: {actual[0]!r}; the limitation recorded for the release is out of date'
    if not actual[0].startswith('refused ') or 'kind and version' not in actual[0]:
        return f'the API refuses the tree of 0.36 for a reason other than its version: {actual[0]!r}'
    return ''


def js_api_refuses_036(cli, js, folder):
    """Compile `choose` natively and judge the API on the tree, not on the comparison of the sources."""
    tree = folder / 'choose-036.json'
    run([cli, 'compile', str(ROOT / admission.DIRECTORY / 'choose.alula.md'), '-o', str(tree)], ROOT)
    text = tree.read_text(encoding='utf-8')
    if text.count('"alula_version":"0.36"') != 1:
        raise ValueError('the compiled choose does not carry the version 0.36 once')
    control = folder / 'choose-035.json'
    control.write_text(text.replace('"alula_version":"0.36"', '"alula_version":"0.35"'), encoding='utf-8')
    verdict = classify_api(api_outcome(js, tree), api_outcome(js, control))
    if verdict:
        raise ValueError(verdict)
    return api_outcome(js, tree)[0]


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
    parser.add_argument('--alula-js', type=Path, help='Alula.js checkout (with src/index.mjs): its refusal of 0.36 is checked')
    parser.add_argument('--corpus-035', action='store_true',
                        help='the cross-environment run on the corpus of 0.35: needs git with the commit of the corpus (a '
                             'plain source archive without it fails), the CLI of 0.35.3 and Alula.js')
    parser.add_argument('--alula-035', type=Path, help='the native CLI of 0.35.3 for --corpus-035')
    parser.add_argument('--corpus-commit', default=CORPUS_035, help='the commit holding the corpus of 0.35')
    args = parser.parse_args()
    try:
        cli = args.alula.resolve(strict=True)
        package = tomllib.loads((ROOT / 'nova.toml').read_text(encoding='utf-8'))['package']['version']
        version = package.rsplit('.', 1)[0]
        if not args.corpus_035:
            files = native(cli, ROOT, package)
            print(f'native {version}: PASS, 6 of 6 on the exact eight inputs (corpus {admission.CORPUS[:10]})')
            if args.alula_js is None:
                print('cross-environment: NOT RUN (pass --alula-js for the recorded refusal of 0.36, '
                      '--corpus-035 for the run on the corpus of 0.35)')
                return 0
            js = args.alula_js.resolve(strict=True)
            source_refusal = js_refuses_036(cli, ROOT, js)
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                api_refusal = js_api_refuses_036(cli, js, Path(tmp))
            print(f'cross-environment {version}: REFUSED by Alula.js; the limitation recorded for the release. '
                  'This is not a cross-environment pass.')
            print(f'  sources: {source_refusal}')
            print(f'  API: {api_refusal}')
            return 0
        if not args.alula_035 or not args.alula_js:
            raise ValueError('--corpus-035 needs --alula-035 and --alula-js')
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            source = archive(args.corpus_commit, Path(tmp) / 'src')
            package_035 = run([args.alula_035.resolve(strict=True), '--version'], ROOT).split()[1]
            if package_035 != '0.35.3':
                raise ValueError(f'the CLI of the corpus of 0.35 is {package_035}, expected 0.35.3')
            files = native(args.alula_035.resolve(strict=True), source, package_035, admission.DIGESTS_035)
            if any(b'alula_version: 0.35' not in files[name] for name in ('choose.alula.md', 'flags.alula.md')):
                raise ValueError('the archived corpus is not the corpus of 0.35')
            report = js_report(args.alula_035.resolve(strict=True), source, args.alula_js.resolve(strict=True))
            expected = expected_report(files, version='0.35')
            expected['corpus'] = args.corpus_commit
            check_report(report, expected)
            print(f'cross-environment 0.35: PASS, native {package_035} and Alula.js on the corpus of {args.corpus_commit[:10]}')
            print(report)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print(f'FAIL Admission: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
