#!/usr/bin/env python3
"""Перенос файлов Алулы с формата 2.25 на 2.26 (задача 239, поток 4 выпуска 2.26; AL-137…AL-143).

Зачем: 2.26 — ломающая версия без переходного периода (журнал изменений, раздел 0): файл `- format: 2.25` пакет `alula` 0.9.0
не читает как 2.26, а руками переносить сотни строк таблиц — ошибки и потерянное время. Скрипт делает механическую часть и
называет места, которые механически не решаются.

Что переносит (файлы `*.alula.md`, в том числе образцы с другим именем, если в шапке `- format: 2.25`):
  - шапка: `- format: 2.26`; строки шапки без маркера получают `- `; `# Функции:`/`# Functions:` с `functions_version` — библиотека
    (`# Библиотека:`, `- library: <латинское имя>`);
  - строки-ключи состояния и «Выхода» без маркера получают `- ` (AL-137); строка `- Читает:` убирается (AL-138);
  - таблицы строк: столбец `№` убран (переходы, развилки, общие события, `## Выход`); у операции событие `сразу` и условие убраны —
    таблица `Действия | Куда`; `—` в ячейках условия, действий и «Куда» — пустая ячейка; событие `deadline` английского файла — `timeout`;
  - «Запрос»: столбец `читает` убран, строки, которые читал только движок (`исполнитель`), убраны (стороне они не уходили; чтения
    2.26 выводит проверка), без строк — нет и строки `- Запрос:`; выражение `—` и выражение, равное имени поля, — пустая ячейка;
  - `## Данные`: столбец `пишет` убран; строки счётчиков сторон (столбец `счётчик`) и данных движка `запрос_вызова`,
    `открытые_запросы` убраны (их заводят загрузчик и библиотека `контракт`, AL-139, AL-141); данное «пишет механика», которое
    файл больше нигде не называет (счётчик стороны без счётчика), убрано вместе со строкой `## Имена`; другое данное механики
    (`возврат_подготовки`, правило 24) остаётся строкой данных — кто его пишет, 2.26 не записывает;
  - `## Концы` — `## Выход`; `## Обязывает` — `## Требует`; пустой раздел (`—`) не пишется;
  - `## Внешние функции`: слова `внешняя функция`/`external fn` перед объявлением убраны (AL-142);
  - `## Подключения`: `функции: <имя> версия N хеш H` и `Пауза(…)` — подзаголовок `### Имя` с `- Файл:`, `- Хеш:` и таблицей
    значений параметров (AL-140); файл библиотеки берётся из папки `libs/` пакета и кладётся рядом с машиной в `libs/`, если его
    там нет (русский — `libs/pause.alula.md`, английский — `libs/pause.en.alula.md`); хеш — по файлу рядом с машиной;
    параметр-примечание `право_записи` становится комментарием `//`;
  - тип `КодСбоя`/`FailCode`, объявленный машиной с кодами контракта, убран (тип даёт библиотека `контракт`, AL-141);
  - `## Части ответа` (слой продукта 2.25): тип части объявлен в `## Типы`, сторона называет его в столбце `части`, событие
    `часть(имя { … })` — `часть { … }`; `## Сигналы` убран (AL-141).
Деревья `*.alula.json` с `"alula_version": "2.25"`: версия — 2.26, у данных убрано поле `writes`, строки счётчиков сторон убраны;
дерево с фрагментами или подключениями скрипт не переносит (место «дерево»: пересобрать из файла `alula compile`).
Тесты `*.alula.test.json` формат 2.26 не меняет (`test/0`, спецификация, раздел 11): скрипт их читает и не правит.

Что НЕ решает сам (выход 1, строка на место `файл:строка: вид: что сделать`):
  - фрагмент 2.25 (`# Фрагмент:`) — библиотека пишется по разделу 9 (`## Требует`, параметры обычных типов); образец — `libs/pause.alula.md`;
  - строка операции с условием или не с событием `сразу`; вторая строка операции;
  - сигнал машины из `## Сигналы` (слой продукта 2.25) в строке обращения к стороне, у которой такого сигнала нет: в 2.26 сигнал
    машины — только сигнал протокола вызова в общих событиях и ПАУЗЕ библиотеки (4.3, 9), свой сигнал машины не объявить
    (строка `## Имена` такого сигнала убирается вместе с разделом);
  - подключение незнакомой библиотеки функций (нет файла в `libs/` пакета) и проза в `## Подключения`;
  - `КодСбоя`, объявленный машиной с кодами, которых нет в контракте (продукт добавляет коды своей библиотекой);
  - дерево с фрагментами/подключениями; файл другого формата, кроме 2.25 и 2.26.
Запуск: `python tools/migrate-alula-226.py [--dry-run] [--alula <программа alula>] <файл или папка>…` (папки — рекурсивно);
с `--alula` (или переменной среды `ALULA`) дерево, рядом с которым лежит файл машины, пересобирается из перенесённого файла
`alula compile` пакета 0.9.0 (реестр и журнал хозяина — рядом с файлом), без неё такое дерево — место «дерево». Код возврата: 0 — перенесено
(или переносить нечего), 1 — перенесено, но остались места из перечня (печатаются на stdout), 2 — ошибка запуска (нет пути,
неизвестный ключ, файл не UTF-8). `--dry-run` ничего не пишет: печатает, какие файлы изменились бы, и те же места.
Повторный запуск на перенесённых файлах ничего не меняет (файл 2.26 не трогается).
"""

import json
import os
import re
import sys

# Поддержка запуска и загрузки по пути через importlib/runpy.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from alula_226_markdown import lib_hash, migrate_md, pause_upgrade
    from alula_226_json import canonical_tree, compile_tree, migrate_tests, migrate_tree, pause_tests
finally:
    sys.path.pop(0)


class Run:
    def __init__(self):
        self.places = []
        self.changed = []
        self.notes = []
        self.upgraded = set()
        self.pause_codes = {}

    def place(self, path, line, kind, todo):
        self.places.append('%s:%d: %s: %s' % (path, line, kind, todo))


# ---- обход -------------------------------------------------------------------------------------------------------------------------------------

def candidates(paths):
    for p in paths:
        if os.path.isdir(p):
            for d, dirs, files in os.walk(p):
                dirs[:] = sorted(x for x in dirs if x not in ('.git', 'target', 'node_modules'))
                for f in sorted(files):
                    if f.endswith('.md') or f.endswith('.alula.json') or f.endswith('.alula.test.json'):
                        yield os.path.join(d, f)
        else:
            yield p


def main(argv):
    paths, dry, alula = [], False, os.environ.get('ALULA') or None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--dry-run':
            dry = True
        elif a == '--alula':
            if i + 1 >= len(argv):
                sys.stderr.write('--alula: нужен путь к программе alula\n')
                return 2
            alula = argv[i + 1]
            i += 1
        elif a.startswith('--'):
            sys.stderr.write('неизвестный ключ %s\n' % a)
            return 2
        else:
            paths.append(a)
        i += 1
    if not paths:
        sys.stderr.write('запуск: python tools/migrate-alula-226.py [--dry-run] [--alula <программа alula>] <файл или папка>...\n')
        return 2
    for p in paths:
        if not os.path.exists(p):
            sys.stderr.write('нет пути: %s\n' % p)
            return 2
    if alula and not os.path.exists(alula):
        sys.stderr.write('нет программы alula: %s\n' % alula)
        return 2
    if alula:
        alula = os.path.abspath(alula)
    run = Run()
    run.dry = dry
    trees, tests, machines = [], [], []
    for path in candidates(paths):
        try:
            with open(path, encoding='utf-8', newline='') as f:
                text = f.read()
        except (UnicodeDecodeError, OSError) as e:
            sys.stderr.write('%s: не прочитан как UTF-8: %s\n' % (path, e))
            return 2
        if path.endswith('.alula.test.json'):
            tests.append(path)
            continue
        if path.endswith('.alula.json'):
            trees.append((path, text))
            continue
        head = text[:4000]
        if not path.endswith('.alula.md') and not re.search(r'^(-\s+)?format:\s*2\.2[56]\s*$', head, re.M):
            continue
        if not re.search(r'^# ', head, re.M):
            continue
        if re.search(r'^# (Машина|Machine):', head, re.M):
            machines.append(path)
        new = migrate_md(path, text, run)
        if new is not None and '\r\n' in text:
            new = new.replace('\n', '\r\n')
        if new is not None and new != text:
            run.changed.append(path)
            if not dry:
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(new)
    for path, text in trees:
        try:
            tree = json.loads(text)
        except ValueError:
            tree = None
        md = path[:-len('.alula.json')] + '.alula.md'
        if isinstance(tree, dict) and tree.get('alula_version') == '2.26':
            if os.path.normpath(md) in run.upgraded and alula and not dry:
                compile_tree(path, md, alula, run)
            elif os.path.normpath(md) in run.upgraded:
                run.place(path, 1, 'дерево', 'файл машины %s перенесён на «Паузу» 0.9.1: пересоберите дерево `alula compile` (или запустите скрипт с --alula)' % md)
            continue
        if isinstance(tree, dict) and tree.get('alula_version') == '2.25' and os.path.exists(md):
            if alula:
                compile_tree(path, md, alula, run)
            else:
                run.place(path, 1, 'дерево', 'рядом файл машины %s: пересоберите дерево `alula compile` (или запустите скрипт с --alula <программа>)' % os.path.basename(md))
            continue
        new = migrate_tree(path, text, run)
        if new is not None and new != text:
            run.changed.append(path)
            if not dry:
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(new)
                if alula:
                    canonical_tree(path, alula, run)
    migrate_tests(tests, machines, [p for p, _ in trees], alula, run)
    pause_tests(tests, alula, run)
    verb ='изменился бы' if dry else 'перенесён'
    for p in run.changed:
        print('%s: %s' % (verb, p))
    for p in run.notes:
        print(p)
    for p in run.places:
        print(p)
    print('итог: файлов %d, мест %d' % (len(run.changed), len(run.places)))
    return 1 if run.places else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
