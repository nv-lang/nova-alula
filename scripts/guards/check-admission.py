"""Keep the shared Admission corpus complete even without the JS checkout."""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / 'lib'))
import admission
import guardlib


def judge(source, args, rep):
    prefix = admission.DIRECTORY + '/'
    if source.mode == 'tree':
        try:
            files = admission.read_folder(Path(source.root) / admission.DIRECTORY)
        except OSError as exc:
            raise guardlib.Unavailable(str(exc)) from exc
    else:
        files = {entry.path[len(prefix):]: source.read(entry)
                 for entry in source.entries()
                 if entry.path.startswith(prefix) and admission.is_input(entry.path)}
    for name, error in admission.check_inputs(files):
        rep.add(prefix + name, None, 'admission-corpus', error)
    return guardlib.Outcome(count=len(files))


if __name__ == '__main__':
    sys.exit(guardlib.run('check-admission', 'файлов Admission', judge))
