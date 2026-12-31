"""The guard of the language of a source: mutations in memory, the tree as the control."""
from pathlib import Path
import runpy
import subprocess
import unittest

root = Path(__file__).resolve().parents[2]
guard = runpy.run_path(str(Path(__file__).with_name('check-source-language.py')))
judge = guard['judge_text']
language_of = guard['language_of']
ROOTS = guard['ROOTS']
paths = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root).decode().split('\0')

RU = '# Машина: Веер\n\n- machine: fan\n- alula_version: 0.36\n'
FAN = (root / 'examples/fan.alula.md').read_text(encoding='utf-8')
BATCH = (root / 'examples/batch.alula.md').read_text(encoding='utf-8')


def lines(path, text, external=frozenset()):
    return [number for number, _, _ in judge(path, text, external)]


class SourceLanguage(unittest.TestCase):
    def test_explicit_language_with_windows_line_endings(self):
        for language in ('en', 'ru'):
            text = f'- machine: Retry\r\n- language: {language}\r\n'
            self.assertEqual(language_of('retry.alula.md', text), language)

    def test_a_russian_file_names_its_own_in_russian(self):
        text = RU + '\n## Данные\n\n| имя | тип | начальное |\n|---|---|---|\n| ответившие | []строка | [] |\n'
        self.assertEqual(lines('examples/x.alula.md', text), [])
        # a datum, a field of a type, a form, a local, a loop variable, a lambda parameter, a parameter of the journal
        mixed = (RU + '\n## Типы\n\n```\nЛинза { name строка }\nИтог перечисление\n  | Done { попытка число }\n```\n\n## Данные\n\n'
                 '| имя | тип | начальное |\n|---|---|---|\n| answered | []строка | [] |\n\n## Состояния\n\n### ЖДУ — обращение\n'
                 '| Событие | Условие | Действия | Куда |\n|---|---|---|---|\n| сигнал(стоп) |  | пусть prior = 1<br>для x из [1] { '
                 'гнездо.добавить([1].map(\\|y\\| y)) }<br>журнал("seen", party: 1) | ЖДУ |\n')
        self.assertEqual(lines('examples/x.alula.md', mixed), [9, 11, 18, 25, 25, 25, 25])

    def test_what_is_external_passes(self):
        """The JSON name, the id, the kind and the counter of a party, the machine, the protocol parameter, a name of the registry."""
        self.assertEqual(lines('examples/fan.alula.md', FAN), [])
        self.assertEqual(lines('libs/pause.alula.md', (root / 'libs/pause.alula.md').read_text(encoding='utf-8')), [])
        protocol = RU + '\n| a |  | журнал("forked", fork: "ИМЯ") | b |\n'
        self.assertEqual(lines('examples/x.alula.md', protocol), [])
        registry = RU + '\n## Типы\n\n```\nAgentProfile { семья str }\n```\n'
        self.assertEqual(lines('examples/x.alula.md', registry, frozenset({'AgentProfile'})), [])
        self.assertEqual(lines('examples/x.alula.md', registry), [9])
        # a text and a comment with a Latin word are not declarations
        self.assertEqual(lines('examples/x.alula.md', RU + '\nСлово `answered` в прозе; "party: 1" в строке.\n'), [])

    def test_an_english_file_names_its_own_in_english(self):
        self.assertEqual(lines('examples/batch.alula.md', BATCH), [])
        self.assertEqual(lines('examples/batch.en.alula.md', BATCH), [])
        cyrillic = BATCH.replace('| answered | []str | [] | — |', '| ответившие | []str | [] | — |')
        if cyrillic is not None:
            self.assertEqual(len(lines('examples/batch.alula.md', cyrillic)), 1)
        by_header = BATCH.replace('- alula_version: 0.36', '- alula_version: 0.36\n- language: en', 1)
        self.assertEqual(lines('examples/batch.alula.md', by_header), [])
        # the language of the header wins over the name of the file
        self.assertEqual(language_of('examples/x.en.alula.md', RU), 'en')
        self.assertEqual(language_of('examples/x.alula.md', RU.replace('- machine: fan\n', '') + '- language: en\n'), 'en')
        # a file without the header of a machine or a library is not judged
        self.assertEqual(language_of('examples/README.md', '# Пример\n'), '')
        self.assertEqual(language_of('examples/x.alula.md', '# Заметка\n\n| answered | str |\n'), '')

    def test_user_files_are_not_judged(self):
        """The guard judges the paths of the kit only: a user's folder is outside the roots, whatever it holds."""
        for outside in ('machines/user.alula.md', 'scripts/accept-175/probe.ru.alula.md', 'src/examples/data.nv', 'examples.md'):
            self.assertFalse(outside.startswith(ROOTS), outside)
        self.assertEqual(lines('examples/x.alula.md', RU + '\n## Данные\n\n| имя | тип | начальное |\n|---|---|---|\n| answered | строка | "" |\n'), [10])
        self.assertEqual(language_of('machines/user.alula.md', RU), 'ru')

    def test_the_tree(self):
        judged = 0
        for path in paths:
            if not path.endswith('.alula.md') or not path.startswith(ROOTS):
                continue
            judged += 1
            with self.subTest(path=path):
                self.assertEqual(lines(path, (root / path).read_text(encoding='utf-8-sig')), [])
        # the three libraries of the kit, the machines of the examples, the probes: the kit is judged, not one file of it
        self.assertGreaterEqual(judged, 26)

    def test_the_pinned_samples_keep_their_external_names(self):
        """The samples of the methodology are originals outside the package: their journal parameters are listed by name."""
        step = (root / 'spec/samples/agent-step.alula.md').read_text(encoding='utf-8')
        self.assertEqual(lines('spec/samples/agent-step.alula.md', step), [])
        # a parameter of the sample that is not in the list is a name of the file and is caught
        extra = step.replace('журнал("turn_failed", reason:', 'журнал("turn_failed", foo: 1, reason:', 1)
        self.assertNotEqual(extra, step)
        found = lines('spec/samples/agent-step.alula.md', extra)
        self.assertEqual(len(found), 1)
        # the same name in a machine of the package is not exempt
        own = RU + '\n| a |  | журнал("x", reason: 1) | b |\n'
        self.assertEqual(lines('examples/x.alula.md', own), [6])
        # the list is per file
        self.assertEqual(lines('spec/samples/libs/pause.alula.md', RU + '\n| a |  | журнал("x", party: 1) | b |\n'), [6])
        self.assertEqual(lines('spec/samples/meeting-definitions.alula.md', RU + '\n| a |  | журнал("x", party: 1) | b |\n'), [])
        # a mutation of every kind in the tree is caught: the datum of fan back in Latin
        back = FAN.replace('| ответившие | []строка | [] | — |', '| answered | []строка | [] | — |')
        self.assertNotEqual(back, FAN)
        self.assertEqual(len(lines('examples/fan.alula.md', back)), 1)


if __name__ == '__main__':
    unittest.main()
