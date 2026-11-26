#!/usr/bin/env python3
"""Explicit v1 import through Alula's native parser and canonical v2 encoder."""
import argparse
from pathlib import Path
import subprocess
import sys


def migrate(source: Path, encoder: Path) -> str:
    result = subprocess.run([str(encoder.resolve()), 'migrate-registry', '--from1',
                             str(source.resolve())], capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode('utf-8', errors='replace').strip())
    output = result.stdout.decode('utf-8').replace('\r\n', '\n')
    lines = output.splitlines()
    if 'registry_version: 2' not in lines:
        raise ValueError('native encoder did not return registry v2')
    if 'language: en' not in lines:
        raise ValueError('native encoder did not return canonical language: en')
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from1', action='store_true', required=True,
                        help='explicitly import structured registry v1 tables')
    parser.add_argument('source', type=Path)
    parser.add_argument('--encoder', type=Path,
                        default=Path(__file__).resolve().parents[1] / 'target/alula.exe')
    parser.add_argument('--output', type=Path,
                        help='write generated output (may be the source); default stdout')
    args = parser.parse_args()
    try:
        output = migrate(args.source, args.encoder)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    if args.output:
        args.output.write_text(output, encoding='utf-8', newline='\n')
    else:
        sys.stdout.buffer.write(output.encode('utf-8'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
