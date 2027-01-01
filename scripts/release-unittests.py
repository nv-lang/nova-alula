"""Run the reviewed Linux selections and require every named case to succeed."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
MODES = {
    "compare-history": ("test_alula_compare", None),
    "compare-native": ("test_alula_compare", "ALULA_NATIVE_COMPARE"),
    "authority": ("test_alula_authority", None),
    "authority-native": ("test_alula_authority", "ALULA_NATIVE_AUTHORITY"),
    "recovery-trace": ("test_recovery_trace", None),
    "timer-scheduler": ("test_watch_timers", None),
}


def cases(suite):
    for entry in suite:
        if isinstance(entry, unittest.TestSuite):
            yield from cases(entry)
        else:
            yield entry


class Results(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.append(test.id())


def verify(suite, expected):
    tests = list(cases(suite))
    if not expected or len(set(expected)) != len(expected) or sorted(t.id() for t in tests) != expected:
        raise SystemExit("Missing, additional or repeated release cases")
    result = unittest.TextTestRunner(resultclass=Results, verbosity=2).run(suite)
    if (not result.wasSuccessful() or result.skipped or result.expectedFailures
            or result.testsRun != len(expected) or sorted(result.passed) != expected):
        raise SystemExit("Incomplete release selection")


def main(mode, binary):
    name, flag = MODES[mode]
    cli = Path(binary).resolve(strict=True)
    if not cli.is_file() or not os.access(cli, os.X_OK):
        raise SystemExit("Missing executable CLI")
    os.environ["ALULA_CLI"] = str(cli)
    for key in ("ALULA_NATIVE_COMPARE", "ALULA_NATIVE_AUTHORITY"):
        os.environ.pop(key, None)
    if flag:
        os.environ[flag] = "1"
    spec = importlib.util.spec_from_file_location(name, HERE.parent / "tools" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    loader = unittest.TestLoader()
    if flag:
        loader.testNamePatterns = ["*.test_real_*"]
    suite = loader.loadTestsFromModule(module)
    manifest = Path(__file__).with_suffix(".txt").read_text(encoding="utf-8").splitlines()
    expected = [x for x in manifest if x.startswith(name + ".") and (not flag or ".test_real_" in x)]
    verify(suite, expected)
    print(f"verified {mode} {len(expected)}", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
