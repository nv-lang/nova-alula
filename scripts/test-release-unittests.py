"""Mutation controls for the release runner."""
import contextlib
import io
from pathlib import Path
import runpy
import unittest

verify = runpy.run_path(str(Path(__file__).with_name("release-unittests.py")))["verify"]


class Sample(unittest.TestCase):
    def test_ok(self):
        pass

    def test_skip(self):
        self.skipTest("control")

    @unittest.expectedFailure
    def test_expected(self):
        self.fail()


good = Sample("test_ok")
verify(unittest.TestSuite([good]), [good.id()])
for tests in ([], [good, good], [Sample("test_skip")], [Sample("test_expected")]):
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            verify(unittest.TestSuite(tests), [t.id() for t in tests])
        except SystemExit as exc:
            if exc.code:
                continue
        raise RuntimeError("Incomplete suite accepted")
print("PASS release unittest controls")
