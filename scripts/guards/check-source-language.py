# -*- coding: utf-8 -*-
"""Страж языка источника: официальные машины и библиотеки названы на языке своего файла.

Зачем: замысел 0.36, раздел 5.1 (3–4): русский файл называет своими словами всё, что объявляет автор — типы и их поля,
    вход, данные, параметры и константы, локальные имена и параметры журнала; английский файл — английскими. Латиница в
    русском файле остаётся только там, где она внешняя: JSON-имя в `## Имена`, идентификатор, вид, настройка, разбор, профиль
    и счётчик стороны (ключи протокола и контракта двигателя), имена реестра хозяина (инструменты и их типы), ключевые слова
    и каталог, `- machine:`/`- library:` и ключи шапки. Смешанное приложение (`answered` в русском `fan`) переписано в 0.36;
    страж не даёт этому вернуться.
Проверяет: в отслеживаемых `.alula.md` (ROOTS): (1) язык файла — `- language:` шапки, иначе `.en.` в имени, иначе русский,
    если есть `- machine:` или `- library:`; (2) в русском файле кириллицу (или `_`) имеет: первое слово первой колонки строк
    таблиц разделов `Данные`, `Вход`, `Параметры`, `Константы` (колонка `имя`), имя типа и имена его полей и форм в блоке
    `## Типы`, имя функции (`функция имя(`), связывание (`пусть имя`), переменная цикла (`для имя из`), параметр лямбды
    (`(|имя| выр`), параметр журнала после `журнал("код",` и `ошибка_машины("код",`; (3) в английском файле те же имена не
    содержат кириллицы. Имя реестра хозяина (блок кода `registry.md` комплекта) и параметр протокола `fork` — внешние:
    пропускаются.
Не проверяет: файлы пользователя (страж судит только пути ROOTS: `examples/`, `libs/`, `probes/`, `spec/samples/`); в образцах
    методологии — параметры журнала из явного списка PINNED (внешние имена первоисточника, который пакет не меняет); слова
    внутри строк и комментариев; колонки таблицы кроме первой; латинские слова вне перечисленных мест (внешние идентификаторы,
    ключевые слова, каталог); смысл причины.
Правило: замысел 0.36, раздел 5.1 (3–4); спецификация, правило 1а (JSON-имя).
"""
import sys

sys.dont_write_bytecode = True

import os
import re

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

import guardlib  # noqa: E402

GUARD = "check-source-language"
ROOTS = ("examples/", "libs/", "probes/", "spec/samples/")
CYR = re.compile(r"[А-Яа-яЁё]")
IDENT = r"[A-Za-zА-Яа-яЁё_][A-Za-z0-9А-Яа-яЁё_]*"
WORD = re.compile(IDENT)
# разделы, где первая колонка строки объявляет имя автора
DECL_SECTIONS = {"данные", "вход", "параметры", "константы", "data", "input", "params", "parameters", "constants"}
TYPE_SECTIONS = {"типы", "types"}
ENUM_WORDS = {"перечисление", "enum"}
# параметр протокола события развилки: имя состояния на проводе
PROTOCOL_PARAMS = {"fork"}
# Образцы методологии (`spec/samples/`): копии внешних первоисточников, закреплённые эталоном имён (`src/machine_agent/cases/`,
# тесты v217). Параметры их журнала — внешние имена образца: перечислены явно, по файлу; имя вне списка — нарушение.
PINNED = {
    "spec/samples/agent-step.alula.md": {"reason", "retry", "retries", "action", "spent", "sent"},
    "spec/samples/meeting-definitions.alula.md": {"reason", "party", "pass", "severity", "decision"},
    "spec/samples/libs/pause.alula.md": set(),
}
JOURNAL = re.compile(r'\b(?:журнал|journal|ошибка_машины|machine_error)\s*\(\s*"[a-z0-9_]+"\s*((?:,\s*' + IDENT + r'\s*:)*)')


def language_of(path, text):
    """`ru`, `en` или `""` (не язык ни того, ни другого: у файла нет шапки машины или библиотеки)."""
    if not path.endswith(".alula.md"):
        return ""
    if ".en.alula.md" in path:
        return "en"
    m = re.search(r"^- language:[ \t]*(\w+)[ \t]*\r?$", text, re.M)
    if m:
        return m.group(1)
    if re.search(r"^-\s*(?:machine|library)\s*:\s*\S", text, re.M) is None:
        return ""
    return "ru"


def registry_names(texts):
    """Имена, которые объявляет реестр хозяина: инструменты и типы его блоков кода (внешние идентификаторы)."""
    names = set()
    for text in texts:
        fence = False
        for line in text.split("\n"):
            if line.lstrip().startswith("```"):
                fence = not fence
                continue
            if not fence:
                continue
            for m in re.finditer(r"^(" + IDENT + r")\s*(?:\(|\{)", line.strip()):
                names.add(m.group(1))
    return names


def _section_of(line):
    title = re.sub(r"^#+\s*", "", line.strip()).split("—")[0].strip().lower()
    return title.split()[0] if title else ""


def _type_names(line):
    """Имена типа, которые объявляет строка блока типов: имя типа, имя формы, имена полей."""
    s = line.strip()
    out = []
    m = re.match(r"^(" + IDENT + r")\s*(?:\{|$|" + "|".join(ENUM_WORDS) + r")", s)
    if m and m.group(1) not in ENUM_WORDS:
        out.append(m.group(1))
    m = re.match(r"^\|\s*(" + IDENT + r")", s)
    if m:
        out.append(m.group(1))
    b = s.find("{")
    if b >= 0:
        inner = s[b + 1:s.rfind("}") if "}" in s else len(s)]
        for item in inner.split(","):
            w = WORD.match(item.strip())
            if w:
                out.append(w.group(0))
    return out


def judge_text(path, text, external=frozenset()):
    """Нарушения одного текста: список (строка, описание)."""
    lang = language_of(path, text)
    if lang not in ("ru", "en"):
        return []
    ru = lang == "ru"
    found = []

    def wrong(word):
        return CYR.search(word) is None if ru else CYR.search(word) is not None

    def why(word, what):
        if ru:
            return ("имя `%s` (%s) объявлено латиницей в русском файле: автор называет его по-русски, а внешним ключом его "
                    "делает строка `## Имена` (JSON-имя), идентификатор стороны или имя реестра" % (word, what))
        return "имя `%s` (%s) объявлено кириллицей в английском файле: автор называет его по-английски, внешний ключ — строка `## Names`" % (word, what)

    def check(no, word, what):
        if word and word != "_" and word not in external and wrong(word):
            found.append((no, "source-language", why(word, what)))

    lines = text.split("\n")
    fence = False
    section = ""
    header = None
    in_types = False
    for no, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("```"):
            fence = not fence
            continue
        if s.startswith("#"):
            section = _section_of(s)
            header = None
            continue
        if fence:
            if section in TYPE_SECTIONS:
                for w in _type_names(s):
                    check(no, w, "тип, форма или поле")
            continue
        if not s.startswith("|"):
            continue
        if re.fullmatch(r"\|[\s\-:|]+\|?", s):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        nxt = lines[no].strip() if no < len(lines) else ""
        if re.fullmatch(r"\|[\s\-:|]+\|?", nxt):
            header = [c.strip(":").lower() for c in cells]
            continue
        if header is not None and header[0] in ("имя", "name") and section in DECL_SECTIONS and cells:
            m = WORD.match(cells[0])
            if m:
                check(no, m.group(0), "объявление в `%s`" % section)
        for m in JOURNAL.finditer(s):
            for pm in re.finditer(IDENT, m.group(1)):
                if pm.group(0) in PROTOCOL_PARAMS or pm.group(0) in PINNED.get(path, ()):
                    continue
                check(no, pm.group(0), "параметр журнала")
    # локальные имена и функции: по всему тексту вне заборов и строк
    body = _outside(text)
    for m in re.finditer(r"\b(?:пусть|let)\s+(" + IDENT + r")", body):
        check(_line_of(body, m.start()), m.group(1), "связывание")
    for m in re.finditer(r"\b(?:для|for)\s+(" + IDENT + r")\s+(?:из|in)\b", body):
        check(_line_of(body, m.start()), m.group(1), "переменная цикла")
    for m in re.finditer(r"\b(?:функция|fn)\s+(" + IDENT + r")\s*\(", body):
        check(_line_of(body, m.start()), m.group(1), "функция")
    for m in re.finditer(r"[(,]\s*\\?\|\s*(" + IDENT + r")\s*\\?\|\s+\S", body):
        check(_line_of(body, m.start()), m.group(1), "параметр лямбды")
    return found


def _outside(text):
    """Текст без заборов кода, строк в кавычках и обратных кавычках (номера строк сохранены)."""
    out = []
    fence = False
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            fence = not fence
            out.append("")
            continue
        if fence:
            out.append("")
            continue
        res = []
        i = 0
        n = len(line)
        while i < n:
            c = line[i]
            if c == '"' or c == "`":
                j = i + 1
                while j < n and line[j] != c:
                    j += 2 if line[j] == "\\" else 1
                res.append(" " * (j - i + 1))
                i = j + 1
                continue
            res.append(c)
            i += 1
        out.append("".join(res))
    return "\n".join(out)


def _line_of(body, at):
    return body.count("\n", 0, at) + 1


def extra(parser):
    parser.add_argument("--files", nargs="+")


def _registry_of(source, entries):
    texts = []
    for e in entries:
        if os.path.basename(e.path) == "registry.md":
            data = source.read(e)
            if data is not None:
                texts.append(data.decode("utf-8", "replace"))
    return registry_names(texts)


def judge(source, args, rep):
    entries = [e for e in source.entries() if e.mode != "160000"]
    external = _registry_of(source, entries)
    count = 0
    for entry in source.changed():
        if entry.mode == "160000" or not entry.path.endswith(".alula.md") or not entry.path.startswith(ROOTS):
            continue
        data = source.read(entry)
        if data is None:
            continue
        text = data.decode("utf-8", "replace")
        if not language_of(entry.path, text):
            continue
        count += 1
        for line, rule, desc in judge_text(entry.path, text, external):
            rep.add(entry.path, line, rule, desc)
    return guardlib.Outcome(count=count)


def run_files(args):
    """Режим образцов: указанные файлы с диска; код 1, если хоть одно нарушение."""
    guardlib.setup_io()
    texts = {}
    for path in args.files:
        with open(path, "rb") as handle:
            texts[path] = handle.read().decode("utf-8-sig")
    external = registry_names(t for p, t in texts.items() if os.path.basename(p) == "registry.md")
    total = 0
    out = []
    for path, text in texts.items():
        for line, rule, desc in judge_text(path, text, external):
            out.append("FAIL %s:%d: %s: %s" % (path, line, rule, desc))
            total += 1
    if total:
        out.append(guardlib.fail(GUARD, total))
    else:
        out.append(guardlib.ok(len(args.files), "файлов .alula.md"))
    sys.stdout.write("\n".join(out) + "\n")
    return 1 if total else 0


def main(argv=None):
    probe = guardlib.build_parser(extra, GUARD).parse_args(argv)
    if probe.files:
        return run_files(probe)
    return guardlib.run(GUARD, "файлов .alula.md", judge, argv=argv, extra=extra,
                        lost="нет ни одного .alula.md под %s" % ", ".join(ROOTS))


if __name__ == "__main__":
    sys.exit(main())
