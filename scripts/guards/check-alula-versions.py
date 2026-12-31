"""AL-144/147. Check current release surfaces, never machine revisions or historical fixtures."""
import json
import runpy
import tomllib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / 'lib'))
import guardlib

# The older versions every reader of this release keeps; a reader may keep more.
OLDER = ('0.32', '0.33', '0.34', '0.35', '0.36', '0.37')
# The version of the trees whose compiled artifacts are still accepted.
LEGACY = ('0.33', '0.34', '0.35', '0.36', '0.37')


migrate_md = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/migrate-alula-235.py'))['migrate_md']


def needs_235(text, registry=False):
    """Would the 0.34 -> 0.35 migration change the text? The script reads a file of 0.34 only, so the header of the
    current version is put down for the question; the migration raises it to 0.35 and the header is put back (only the header is restored here)."""
    down = re.sub(r'^((?:- )?alula_version:[ \t]*)0\.38', r'\g<1>0.34', text, flags=re.M)
    up = re.sub(r'^((?:- )?alula_version:[ \t]*)0\.35', r'\g<1>0.38', migrate_md(down, registry), flags=re.M)
    return up != text


def check(files, report):
    def one(path, pattern, expected=None):
        hits = re.findall(pattern, files.get(path, ''), re.M)
        if len(hits) != 1 or (expected is not None and hits != [expected]):
            report(path, f'{pattern}: expected {expected or "one version"}, found {hits}')
            return ''
        return hits[0]

    try:
        package = tomllib.loads(files['nova.toml'])['package']['version']
        if not isinstance(package, str) or not re.fullmatch(r'\d+\.\d+\.\d+', package):
            raise ValueError('expected major.minor.patch')
    except (ValueError, KeyError, TypeError) as error:
        report('nova.toml', str(error))
        return
    version = '0.38' if package.startswith(('0.39.', '0.40.')) else package.rsplit('.', 1)[0]
    one('src/alula_cli/help.nv', r'^export const PROGRAM_VERSION = "([^"]+)"', package)
    one('README.md', r'^alula\s*=\s*\{[^}]*version\s*=\s*"([^"]+)"', package)
    build = files.get('README.md', '').partition('## Build and check\n')[2].split('\n## ', 1)[0]
    # The Oracle of the release is pinned once, in oracle.pin: the build script compares the compiler with it, and every
    # current instruction names that version. The three forms of one release: the version, the tag of the release, the path of its SDK.
    pin = files.get('oracle.pin', '').strip()
    if not re.fullmatch(r'\d+\.\d+\.\d+', pin):
        report('oracle.pin', f'expected one version major.minor.patch, found {pin!r}')
        pin = ''
    if 'oracle.pin' not in files.get('scripts/build-alula.ps1', ''):
        report('scripts/build-alula.ps1', 'the build script does not compare the compiler with oracle.pin')
    pairs = re.findall(r'^Alula (\d+(?:\.\d+)+)[^\n]*?Nova Oracle (\d+(?:\.\d+)+)', files.get('README.md', '').split('## What is here', 1)[0], re.M)
    if len(pairs) != 1 or pairs[0][0] != package:
        report('README.md', f'expected one line "Alula {package} ... Nova Oracle <version>", found {pairs}')
    elif pin and pairs[0][1] != pin:
        report('README.md', f'Alula {package} targets Nova Oracle {pairs[0][1]}, the pin is {pin}')
    forms = (
        ('the version', r'[Nn]ova Oracle \[?(\d+(?:\.\d+)+)'),
        ('the tag of the release', r'releases/tag/oracle-v(\d+(?:\.\d+)+)'),
        ('the path of the SDK', r'nova-oracle-(\d+(?:\.\d+)+)-[\w-]+/setup-env\.ps1'),
    )
    for form, pattern in forms:
        hits = re.findall(pattern, build)
        if not hits:
            report('README.md', f'Build and check names no {form} of the Oracle')
        for hit in hits:
            if pin and hit != pin:
                report('README.md', f'Build and check names {form} {hit} of the Oracle, the pin is {pin}')
    # A current instruction of any README of the package (a command that loads an Oracle, a download of its release, a
    # heading of a run section) names the pinned Oracle; prose that tells the history is free.
    commands = (
        ('the path of the SDK', r'nova-oracle-(\d+(?:\.\d+)+)(?:-[\w.]+)?-[\w-]+/setup-env\.ps1'),
        ('the tag of the release', r'(?:releases/tag/|gh release download )oracle-v(\d+(?:\.\d+)+)'),
        ('the version', r'^#{1,6} .*[Nn]ova Oracle (\d+(?:\.\d+)+)\s*\)?\s*$'),
    )
    for path, text in files.items():
        if not path.endswith('README.md') or path == 'README.md':
            continue
        for number, line in enumerate(text.split('\n'), 1):
            for form, pattern in commands:
                for hit in re.findall(pattern, line):
                    if pin and hit != pin:
                        report(path, f'line {number} names {form} {hit} of the Oracle, the pin is {pin}')
    for suffix in ('', '.en'):
        path = 'spec/alula-spec' + suffix + '.md'
        one(path, r'^# .* (?:версия|version) ([\d.]+)\s*$', version)
        one(path, r'^\*\*(?:Версия языка в дереве|The language version in the tree)\*\*.*?`"([^"]+)"`', version)

        continuation = 'spec/alula-spec-7-12' + suffix + '.md'
        if not files.get(continuation, '').startswith('## 7. '):
            report(continuation, 'expected the specification continuation starting at section 7')

        # Check the grammar and examples in both parts of the specification.
        for part in (path, continuation):
            if re.search(r'\b(?:then|то)\s*\{|\.(?:filter|фильтр|map|отобразить|any|любой|all|все|count|количество|first_where|первый_где)\(\s*(?:\||\w+\s*=>)', files.get(part, '')):
                report(part, 'retired conditional or lambda syntax in the specification')

    table = 'src/machine_table/json.nv'
    one(table, r'^export const ALULA_VERSION = "([^"]+)"', version)
    one(table, r'^export fn alula_versions\(\).*=> \[(.*)\]$', 'ALULA_VERSION')
    # Every reader must keep every older version; more older versions and history are free.
    # `const`: the current version must come from ALULA_VERSION, so a release bump moves the reader.
    def accepted(path, pattern, required, const):
        hits = re.findall(pattern, files.get(path, ''), re.M)
        found = {a or b for a, b in re.findall(r'"([\d.]+)"|(ALULA_VERSION)', hits[0] if hits else '')}
        values = found | ({version} if 'ALULA_VERSION' in found else set())
        if len(hits) != 1 or not set(required) <= values or (const and 'ALULA_VERSION' not in found):
            report(path, f'must accept {sorted(required)}{" through ALULA_VERSION" if const else ""}, found {sorted(found)}')

    for path, name in [(table, 'alula_versions_read'), ('src/machine_text/lang.nv', 'format_versions')]:
        accepted(path, rf'^.*fn {name}\(\).*=> \[(.*)\]$', OLDER, True)
    accepted('src/machine_text/library.nv', r'^    if format != .*&& !old \{', OLDER, True)
    accepted('src/machine_text/render_states.nv', r'^.*tree_version != "" && tree_version != .* \{', OLDER, True)
    accepted('src/syntax/types.nv', r'^    if version != .* \{ return Err\(SyntaxError', OLDER + (version,), False)
    accepted('src/machine/host.nv', r'^.*if key == "alula_version" && .* \{', LEGACY + (version,), False)
    for path in ('src/alula_cli/commands.nv', 'src/machine_manifest/artifact_v2.nv'):
        accepted(path, r'^.*if def\.alula_version != .* \{', LEGACY + (version,), False)
    jname = re.findall(r'"([\d.]+)"', files.get('src/machine_text/jname.nv', '').split('format_versions()', 1)[0])
    if not set(OLDER) | {'2.25'} <= set(jname):
        report('src/machine_text/jname.nv', f'must hash the versions {sorted(OLDER)}, found {sorted(set(jname))}')
    one('src/machine_text/jname.nv', r'\|\| format == (\S+) \{ return "[0-9a-f]+"', 'ALULA_VERSION')
    one('src/machine_text/machine.nv', r'kv\("kind", js\("machine"\)\), kv\("alula_version", js\(([^)]+)\)\)', 'ALULA_VERSION')
    one('src/machine_text/render_states.nv', r'out\.push\("- alula_version: (.*)"\)', '$' + '{ALULA_VERSION}')
    one('src/machine_text/lang.nv', r'^fn version_strict\(version str\).*=> (.*)$', 'format_versions().contains(version)')
    one('src/machine_text/machine.nv', r'!([a-z_]+)\(\)\.contains\(format\)', 'format_versions')
    one(table, r'!([a-z_]+)\(\)\.contains\(language_version\)', 'alula_versions_read')
    one('src/syntax/source.nv', r'parse_tree_type\("int>=\$\{text\}", "([^"]+)"\)', version)
    one('src/machine/spec.nv', r'parse_spec_version\(text, defs, "([^"]+)"\)', version)
    one('src/machine/host.nv', r'\\nalula_version: ([\d.]+)\\nlanguage:', version)
    one('src/machine/host.nv', r'required headers: registry_version: 2, alula_version: ([\d.]+),', version)
    for pattern in (r'executor\.version != "([^"]+)"', r'ExecutorIdentity \{ name: "alula", version: "([^"]+)"'):
        one('src/machine_manifest/artifact_v2.nv', pattern, package)

    schema = 'src/machine/schema/machine-2.schema.json'
    try:
        versions = json.loads(files[schema])['properties']['alula_version']['enum']
        if versions[0] != version or not set(OLDER) <= set(versions):
            report(schema, f'expected current version {version} first, then {sorted(OLDER)}')
    except (ValueError, KeyError, TypeError, IndexError):
        report(schema, 'missing version enum')
    for path in ('src/thin_host/registry.md', 'src/machine/registry72_v2.fixture'):
        if path in files and needs_235(files[path], True):
            report(path, 'registry still needs tools/migrate-alula-235.py')
        one(path, r'^alula_version:\s*(\S+)\s*$', version)
    # The shipped kit names its version explicitly; a tree of a user may omit `alula_version` (the spec allows it).
    for path, text in files.items():
        if not path.startswith(('libs/', 'examples/', 'spec/samples/')):
            continue
        if path.endswith(('.alula.md', '/registry.md')):
            one(path, r'^(?:- )?alula_version:\s*(\S+)\s*$', version)
            if needs_235(text, path.endswith('/registry.md')):
                report(path, 'source still needs tools/migrate-alula-235.py')
        elif path.endswith('.alula.json'):
            try:
                root = json.loads(text)
            except ValueError:
                report(path, 'invalid machine JSON')
                continue
            if not isinstance(root, dict):
                report(path, 'invalid machine JSON')
            elif 'alula_version' not in root:
                report(path, f'the shipped tree must name alula_version {version} explicitly')
            elif root['alula_version'] != version:
                report(path, f'expected alula_version {version}')


def relevant(path):
    if path.endswith('README.md'):
        # every README of the package; the notes of the survey (spikes/) and the documents of tasks (docs/) tell the history
        return not path.startswith(('spikes/', 'docs/'))
    if path in ('oracle.pin', 'scripts/build-alula.ps1'):
        return True
    if path.startswith(('libs/', 'examples/', 'spec/samples/')):
        return path.endswith(('.alula.md', '/registry.md', '.alula.json'))
    return path in {
        'README.md', 'nova.toml', 'src/thin_host/registry.md', 'src/machine/registry72_v2.fixture',
        'src/syntax/source.nv', 'spec/alula-spec.md', 'spec/alula-spec.en.md',
        'spec/alula-spec-7-12.md', 'spec/alula-spec-7-12.en.md',
        'src/alula_cli/help.nv', 'src/alula_cli/commands.nv', 'src/machine/host.nv',
        'src/machine/spec.nv', 'src/syntax/types.nv', 'src/machine_manifest/artifact_v2.nv',
        'src/machine/schema/machine-2.schema.json', 'src/machine_table/json.nv',
        'src/machine_text/lang.nv', 'src/machine_text/machine.nv', 'src/machine_text/jname.nv',
        'src/machine_text/library.nv', 'src/machine_text/render_states.nv',
    }


def judge(source, args, rep):
    files = {}
    for entry in source.entries():
        if relevant(entry.path):
            data = source.read(entry)
            if data is None:
                continue
            try:
                files[entry.path] = data.decode('utf-8-sig').replace('\\r\\n', '\\n')
            except UnicodeDecodeError as error:
                rep.add(entry.path, None, 'release-version', f'not UTF-8: {error}')
    check(files, lambda p, msg: rep.add(p, None, 'release-version', msg))
    return guardlib.Outcome(count=len(files))


if __name__ == '__main__':
    sys.exit(guardlib.run('check-alula-versions', 'файлов', judge, lost='нет файлов'))
