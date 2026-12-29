# -*- coding: utf-8 -*-
"""Страж копий языка: то, что тесты встраивают в модули, равно первоисточнику в `spec/`.

Зачем: `embed_str` читает файл рядом с модулем, поэтому таблица слов и образцы лежат в `src/` копиями; первоисточник один — `spec/`
    (с версии 0.3.2 пакета). Копия, которая разошлась с ним молча, даёт тестам неверные слова или образец, а правда живёт в другом месте.
Проверяет: (а) `src/machine_text/alula-keywords.tsv` равна `spec/alula-keywords.tsv` (окончания строк не считаются);
    (б) три образца в `src/machine_agent/cases/` (`agent-step-methodology-222.alula.txt`, `.en.alula.txt`, `meeting-methodology-222.alula.txt`)
    после переноса на 2.26, на 0.27 и на 0.28 скриптами `tools/migrate-alula-226.py`, `tools/migrate-alula-227.py` и `tools/migrate-alula-228.py` равны образцам `spec/samples/` (`agent-step.alula.md`, `agent-step.en.alula.md`,
    `meeting-definitions.alula.md`) по структурным строкам (заголовки, таблицы, строки-ключи, код), со ссылками вида `[текст](цель)` снятыми: копии для тестов остаются такими, какими образцы вышли из методики
    в форме 2.25 (их хеши закреплены тестами; шов 2.25 текстов тестов, задача 239), образцы `spec/samples/` — формы 0.28, ссылки в них переписаны
    под файлы пакета, а проза правится руками (перенос её не трогает, переводчик её пропускает — P-1). Хеш подключения перенос берёт из файла библиотеки рядом с образцом (`spec/samples/libs/`) — с диска, а не из индекса.
Не проверяет: смысл слов и образцов (это тесты и `tools/check-alula-*.py`); остальные файлы `cases/`.
Правило: задача 155 продукта (переезд первоисточника языка в пакет).

Пометок-исключений у этого стража нет.
"""
import sys

sys.dont_write_bytecode = True

import os
import re

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

import guardlib  # noqa: E402
import importlib.util  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def migrated(text, origin):
    """Текст копии 2.25 после переноса на 2.26 и на 0.27 скриптами пакета (как если бы копия лежала на месте образца)."""
    spec = importlib.util.spec_from_file_location("migrate_alula_226", os.path.join(ROOT, "tools", "migrate-alula-226.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    run = mod.Run()
    run.dry = True
    out = mod.migrate_md(os.path.join(ROOT, origin), text, run)
    text = text if out is None else out
    # then 2.26 -> 0.27 (task 244): the header, the requirements, the party `machine` without the types, the hashes of the connections
    spec = importlib.util.spec_from_file_location("migrate_alula_227", os.path.join(ROOT, "tools", "migrate-alula-227.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.migrate_md(os.path.join(ROOT, origin), text, mod.Run(True))
    text = text if out is None else out
    # then 0.27 -> 0.28 (task 253): the header `alula_version: 0.28`, the parties of eight columns, the keys one per item, the words with the underscore
    spec = importlib.util.spec_from_file_location("migrate_alula_228", os.path.join(ROOT, "tools", "migrate-alula-228.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.migrate_md(os.path.join(ROOT, origin), text, mod.Run(True))
    text = text if out is None else out
    # then 0.28 -> 0.29 (the epic 0.29, result B): the header `alula_version: 0.29`
    spec = importlib.util.spec_from_file_location("migrate_alula_229", os.path.join(ROOT, "tools", "migrate-alula-229.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.migrate_md(os.path.join(ROOT, origin), text, mod.Run(True))
    text = text if out is None else out
    # then 0.29 -> 0.30 (AL-158): the header `alula_version: 0.30`, the section `## Инструменты` / `## Tools`
    spec = importlib.util.spec_from_file_location("migrate_alula_230", os.path.join(ROOT, "tools", "migrate-alula-230.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.migrate_md(os.path.join(ROOT, origin), text, mod.Run(True))
    text = text if out is None else out
    # then 0.30 -> 0.31 (AL-159): the header `alula_version: 0.31`, the lambda in the form of Nova
    spec = importlib.util.spec_from_file_location("migrate_alula_231", os.path.join(ROOT, "tools", "migrate-alula-231.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.migrate_md(os.path.join(ROOT, origin), text, mod.Run(True))
    text = text if out is None else out
    # then 0.31 -> 0.32 (AL-160): the header `alula_version: 0.32`, the tree type words str/f64
    spec = importlib.util.spec_from_file_location("migrate_alula_232", os.path.join(ROOT, "tools", "migrate-alula-232.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.migrate_md(os.path.join(ROOT, origin), text, mod.Run(True))
    text = text if out is None else out
    # then 0.32 -> 0.33 (AL-161): the header `alula_version: 0.33`, the kind of a party `сервис`
    spec = importlib.util.spec_from_file_location("migrate_alula_233", os.path.join(ROOT, "tools", "migrate-alula-233.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.migrate_md(os.path.join(ROOT, origin), text, mod.Run(True))
    text = text if out is None else out
    import runpy
    migrate = runpy.run_path(os.path.join(ROOT, "tools", "migrate-alula-234.py"))
    current = runpy.run_path(os.path.join(ROOT, "tools", "migrate-alula-235.py"))
    # then 0.35 -> 0.36: the header `alula_version: 0.36` (tools/migrate-alula-236.py changes a file by files; here only the header of the text)
    of236 = runpy.run_path(os.path.join(ROOT, "tools", "migrate-alula-236.py"))
    text = of236["header"].sub(r"\g<1>0.36\2", current["migrate_md"](migrate["migrate_md"](text)))
    of237 = runpy.run_path(os.path.join(ROOT, "tools", "migrate-alula-237.py"))
    text = of237["migrate_header"](text)
    text = runpy.run_path(os.path.join(ROOT, "tools", "migrate-alula-238.py"))["migrate_header"](text)
    # Pinned include digests after raising the embedded samples' libraries to 0.38.
    hashes = {"91da28756d5c": "3a7c54d28e9f", "871ecaf52694": "4aff70efe097", "1d06aada51b8": "b4aa18879a50"}
    return re.sub(r"^(- (?:Хеш|Hash): )([0-9a-f]{12})$", lambda m: m[1] + hashes.get(m[2], m[2]), text, flags=re.M)

LINK = re.compile(r'\[(?:[^\[\]]|\[[^\]]*\])*\]\([^)\s]*(?:\s+"[^"]*")?\)')

# A line of prose (a comment for the reader, P-1): not a heading, not a row of a table, not a key line of a list, not a line of a block of code.
def is_prose(lines):
    out = []
    fence = False
    for line in lines:
        if line.startswith("```"):
            fence = not fence
            out.append(False)
            continue
        if fence:
            out.append(False)
            continue
        s = line.lstrip()
        out.append(bool(s) and not s.startswith("#") and not s.startswith("|") and not s.startswith("-") and not s.startswith(">") and not s.startswith("//"))
    return out

# (копия, первоисточник, сравнивать ли без ссылок; у образцов копия сравнивается после переноса на 2.26)
PAIRS = [
    ("src/machine_text/alula-keywords.tsv", "spec/alula-keywords.tsv", False),
    ("src/machine_agent/cases/agent-step-methodology-222.alula.txt", "spec/samples/agent-step.alula.md", True),
    ("src/machine_agent/cases/agent-step-methodology-222.en.alula.txt", "spec/samples/agent-step.en.alula.md", True),
    ("src/machine_agent/cases/meeting-methodology-222.alula.txt", "spec/samples/meeting-definitions.alula.md", True),
]


def normal(data, without_links, origin=None):
    text = data.decode("utf-8", "replace").replace("\r\n", "\n")
    if origin is not None:
        text = migrated(text, origin)
    return LINK.sub("[]()", text) if without_links else text


def judge(source, args, rep):
    by_path = dict((e.path, e) for e in source.entries())
    count = 0
    for copy, origin, without_links in PAIRS:
        missing = [p for p in (copy, origin) if p not in by_path]
        if missing:
            rep.add(missing[0], None, "no-file", "нет файла пары копия/первоисточник: %s и %s" % (copy, origin))
            continue
        a = source.read(by_path[copy])
        b = source.read(by_path[origin])
        count += 1
        if a is None or b is None:
            rep.add(copy, None, "no-file", "файл пары не прочитан")
            continue
        x, y = normal(a, without_links, origin if without_links else None).split("\n"), normal(b, without_links).split("\n")
        if without_links:
            # the prose of the samples is edited by hand (the migration scripts touch it not, and the copies are pinned by the fingerprints of the tests): the comparison is of the structural lines
            x = [line for line, prose in zip(x, is_prose(x)) if not prose]
            y = [line for line, prose in zip(y, is_prose(y)) if not prose]
        if x == y:
            continue
        first = next((i for i in range(min(len(x), len(y))) if x[i] != y[i]), min(len(x), len(y)))
        rep.add(copy, first + 1, "copy-differs", "копия расходится с %s (первая разница на строке %d)%s" % (
            origin, first + 1, ", ссылки и проза не считаются, копия — после переноса на 0.30" if without_links else ""))
    return guardlib.Outcome(count=count)


if __name__ == "__main__":
    sys.exit(guardlib.run("check-spec-copies", "пар копия/первоисточник", judge,
                          lost="нет ни одной пары копия/первоисточник"))
