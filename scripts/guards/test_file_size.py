import hashlib
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

GUARD = Path(__file__).with_name("guard-file-size.py").resolve()
judge = runpy.run_path(str(GUARD))["judge"]
guardlib = judge.__globals__["guardlib"]


class FileSizeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True)

    def put(self, path, data):
        (self.root / path).write_bytes(data)

    def run_guard(self, *args):
        return subprocess.run(
            [sys.executable, str(GUARD), "--root", str(self.root), *args],
            capture_output=True, text=True, encoding="utf-8",
        )

    def test_limit_with_crlf_utf8_and_unterminated_last_line(self):
        path = "два слова.txt"
        thousand = ("строка\u2028ещё\r\n" * 1000).encode()
        self.put(path, thousand)
        self.git("add", "--", path)
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "snapshot at the limit")
        self.put("untracked.txt", thousand + b"x")
        self.assertEqual(self.run_guard().returncode, 0)
        self.put(path, thousand + "хвост".encode())
        result = self.run_guard()
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{path}: размер: 1001", result.stdout)
        self.assertEqual(self.run_guard("--index").returncode, 0)
        self.git("add", "--", path)
        self.assertEqual(self.run_guard("--index").returncode, 1)
        self.assertEqual(self.run_guard("--commit", "HEAD").returncode, 0)

    def test_physical_line_count(self):
        count = judge.__globals__["physical_lines"]
        for data, expected in ((b"", 0), (b"\n", 1), (b"a\r\nb", 2),
                               (b"a\rb", 1), (b"x\n" * 1001, 1001)):
            with self.subTest(data=data[:16]):
                self.assertEqual(count(data), expected)

    def test_archive_must_remain_tracked_and_byte_identical(self):
        path = "original.md"
        data = b"x\r\n" * 1001
        self.put(path, data)
        self.git("add", "--", path)
        archives = ((path, hashlib.sha256(data).hexdigest(), "test fixture source"),)

        def findings(mode="tree"):
            source = guardlib.Source(str(self.root), mode=mode)
            self.addCleanup(source.close)
            report = guardlib.Report()
            with patch.dict(judge.__globals__, ARCHIVAL_ORIGINALS=archives):
                judge(source, None, report)
            return report.findings

        self.assertEqual(findings(), [])
        self.put(path, data.replace(b"\r\n", b"\n"))
        self.assertEqual(findings()[0][:3], (path, None, "архив"))
        self.assertEqual(findings("index"), [])
        self.put(path, data)
        self.git("rm", "-q", "--cached", "--", path)
        self.assertEqual(findings()[0][:3], (path, None, "архив"))


if __name__ == "__main__":
    unittest.main()
