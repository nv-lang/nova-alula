"""AL-144/147. Check current release surfaces, never machine revisions or historical fixtures."""
import json
import tomllib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / 'lib'))
import guardlib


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
    version = package.rsplit('.', 1)[0]
    one('src/alula_cli/help.nv', r'^export const PROGRAM_VERSION = "([^"]+)"', package)
    one('README.md', r'^alula\s*=\s*\{[^}]*version\s*=\s*"([^"]+)"', package)
    one('README.md', r'^Alula ([\d.]+) targets Nova Oracle ', package)
    oracle = one('README.md', r'^Alula [\d.]+ targets Nova Oracle ([\d.]+) with Clang')
    one('README.md', r'^Load the Nova Oracle ([\d.]+) environment', oracle)
    one('README.md', r'^\. .*/nova-oracle-([\d.]+)-windows-x86_64/setup-env\.ps1', oracle)
    for suffix in ('', '.en'):
        path = 'spec/alula-spec' + suffix + '.md'
        one(path, r'^# .* (?:версия|version) ([\d.]+)\s*$', version)
        one(path, r'^\*\*(?:Версия языка в дереве|The language version in the tree)\*\*.*?`"([^"]+)"`', version)

    table = 'src/machine_table/json.nv'
    one(table, r'^export const ALULA_VERSION = "([^"]+)"', version)
    one(table, r'^export fn alula_versions\(\).*=> \[(.*)\]$', 'ALULA_VERSION')
    for path, name in [(table, 'alula_versions_read'), ('src/machine_text/lang.nv', 'format_versions')]:
        values = one(path, rf'^(?:export )?fn {name}\(\).*=> \[(.*)\]$')
        if 'ALULA_VERSION' not in [v.strip() for v in values.split(',')]:
            report(path, f'{name} must read ALULA_VERSION')
    one('src/machine_text/machine.nv', r'kv\("kind", js\("machine"\)\), kv\("alula_version", js\(([^)]+)\)\)', 'ALULA_VERSION')
    one('src/machine_text/render_states.nv', r'out.push\("- alula_version: (.*)"\)', '$' + '{ALULA_VERSION}')
    one('src/machine_text/library.nv', r'^    if format != (\S+) .*&& !old \{', 'ALULA_VERSION')
    one('src/machine/host.nv', r'\\nalula_version: ([\d.]+)\\nlanguage:', version)
    one('src/machine/host.nv', r'key == "alula_version" && value != "([^"]+)"', version)
    one('src/machine_text/lang.nv', r'^fn version_strict\(version str\).*=> (.*)$', 'format_versions().contains(version)')
    one('src/machine_text/jname.nv', r'\|\| format == (\S+) \{ return "[0-9a-f]+"', 'ALULA_VERSION')
    one('src/machine/spec.nv', r'parse_spec_version\(text, defs, "([^"]+)"\)', version)
    one('src/syntax/types.nv', r'if version != .*version != "([^"]+)" \{ return Err', version)
    one('src/machine_text/render_states.nv', r'tree_version != "" && tree_version != (\S+)', 'ALULA_VERSION')
    one('src/machine_text/machine.nv', r'!([a-z_]+)\(\).contains\(format\)', 'format_versions')
    one('src/machine_table/json.nv', r'!([a-z_]+)\(\).contains\(language_version\)', 'alula_versions_read')
    for path in ('src/alula_cli/commands.nv', 'src/machine_manifest/artifact_v2.nv'):
        one(path, r'if def.alula_version != "([^"]+)"', version)
    for pattern in (r'executor.version != "([^"]+)"', r'ExecutorIdentity \{ name: "alula", version: "([^"]+)"'):
        one('src/machine_manifest/artifact_v2.nv', pattern, package)

    schema = 'src/machine/schema/machine-2.schema.json'
    try:
        versions = json.loads(files[schema])['properties']['alula_version']['enum']
        if versions[0] != version:
            report(schema, f'expected current version {version} first')
    except (ValueError, KeyError, TypeError, IndexError):
        report(schema, 'missing version enum')
    for path, text in files.items():
        if not path.startswith(('libs/', 'examples/', 'spec/samples/')):
            continue
        if path.endswith(('.alula.md', '/registry.md')):
            one(path, r'^(?:- )?alula_version:\s*(\S+)\s*$', version)
        elif path.endswith('.alula.json'):
            try:
                root = json.loads(text)
                if root.get('alula_version') != version:
                    report(path, f'expected alula_version {version}')
            except (ValueError, AttributeError):
                report(path, 'invalid machine JSON')


def relevant(path):
    if path.startswith(('libs/', 'examples/', 'spec/samples/')):
        return path.endswith(('.alula.md', '/registry.md', '.alula.json'))
    return path in {
        'README.md', 'nova.toml', 'spec/alula-spec.md', 'spec/alula-spec.en.md',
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
            if data is not None:
                files[entry.path] = data.decode('utf-8-sig').replace('\\r\\n', '\\n')
    check(files, lambda p, msg: rep.add(p, None, 'release-version', msg))
    return guardlib.Outcome(count=len(files))


if __name__ == '__main__':
    sys.exit(guardlib.run('check-alula-versions', 'файлов', judge, lost='нет файлов'))
