"""Регрессии проверки карточек в дереве, индексе и коммите."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).with_name("check-task-numbers.py").resolve()
TEXT = """# Задача 183. Проверка

- Статус: открыта
- Цель: проверить
- Целевой релиз: не назначен
- Критерии приёмки: отклонить дубль
"""


class Tasks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q")
        self.tasks = self.root / "docs/tasks"
        self.tasks.mkdir(parents=True)
        self.card = self.tasks / "183-check.ru.md"
        self.card.write_text(TEXT, encoding="utf-8")
        self.index = self.root / "docs/tasks.md"
        self.index.write_text("- [183. Проверка](tasks/183-check.ru.md)", encoding="utf-8")
        self.git("add", ".")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True)

    def check(self, rule, *flags):
        result = subprocess.run([sys.executable, str(GUARD), "--root", str(self.root), "--ci", *flags],
                                capture_output=True)
        self.assertEqual(result.returncode, int(bool(rule)), result)
        self.assertIn(rule.encode(), result.stdout + result.stderr)

    def test_index_and_commit(self):
        self.check("", "--index")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
        (self.tasks / "183-other.md").write_text(TEXT, encoding="utf-8")
        self.git("add", ".")
        self.check("task-duplicate", "--index")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "duplicate")
        self.check("task-duplicate", "--commit", "HEAD")

    def test_header(self):
        self.card.write_text(TEXT.replace("183", "184"), encoding="utf-8")
        self.check("task-title")
        self.check("", "--index")
        self.card.write_text(TEXT.replace("открыта", ""), encoding="utf-8")
        self.check("task-field")

    def test_registry(self):
        self.index.write_text("", encoding="utf-8")
        self.check("task-index")
        self.index.write_text("- [183. Проверка](tasks/183-missing.md)", encoding="utf-8")
        self.check("task-link")

    def test_filename(self):
        (self.tasks / "unnumbered.md").write_text(TEXT, encoding="utf-8")
        self.git("add", ".")
        self.check("task-number", "--index")


if __name__ == "__main__":
    unittest.main()
