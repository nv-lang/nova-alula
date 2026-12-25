# -*- coding: utf-8 -*-
"""Страж ручных копий списков: список копирует `clone()`, а не цикл с `push`.

Зачем: копия списка, собранная руками (`mut out = []T.new()` и `for x in xs { out.push(x) }`), — это
    обход пункта 45 Oracle (`mut out = xs` на `ro` списке — `E_READONLY_COERCE`), который на 0.1.19 больше
    не нужен: `xs.clone()` компилируется и для параметра без `mut`, и для `ro` связывания, и даёт независимую
    копию. Ручная копия длиннее, тише расходует память на рост и прячет, что это копия; класс таких мест
    (74 в 0.36) убран за один проход, и страж не даёт ему вернуться.
Проверяет: в отслеживаемых файлах `.nv` (`src/`, `probes/`, `tools/`) нет пары строк `mut X = []T.new()` и
    сразу за ней `for v in SRC { X.push(v) }` (тело из одного `push` переменной цикла на той же строке или
    на следующих двух), если строкой выше (последний комментарий перед парой) не стоит пометка
    `copy-by-hand:` с причиной — так помечены копии из итератора `split` (у `SplitIter` нет `clone`).
    Режим `--files <файл>...` — указанные файлы с диска (так страж проверяют на образцах самопроверки).
Не проверяет: копии, в которых тело цикла делает что-то ещё (это не копия, а преобразование); копии списков
    через `concat`, `map` и прочие функции стандартной библиотеки; смысл причины в пометке (её смотрит
    приёмка по diff).
Правило: замысел 0.36, раздел 5.1 (ручные циклы копирования в аудите стандартной библиотеки); пункт 45
    `spikes/env/README.md`.

Пометка-исключение одна: `// copy-by-hand: <причина>` строкой выше `mut`.
"""
import sys

sys.dont_write_bytecode = True

import os
import re

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

import guardlib  # noqa: E402

GUARD = "check-manual-copies"
ROOTS = ("src/", "probes/", "tools/")
MARK = re.compile(r"copy-by-hand:\s*\S")
EMPTY = re.compile(r"^(\s*)mut\s+(\w+)\s*=\s*\[\][\w.]*\(\)\s*$")
# `for v in SRC { X.push(v) }` одной строкой, или `for v in SRC {`, `X.push(v)`, `}` тремя строками.
ONE_LINE = "for\\s+(\\w+)\\s+in\\s+[^\\n{}]+?\\s*\\{\\s*{x}\\.push\\(\\1\\)\\s*\\}\\s*"
HEAD = "for\\s+(\\w+)\\s+in\\s+[^\\n{}]+?\\s*\\{\\s*"


def judge_text(text):
    """Нарушения одного текста: список (строка `mut`, описание)."""
    lines = text.split("\n")
    found = []
    for i, line in enumerate(lines[:-1]):
        m = EMPTY.match(line)
        if not m:
            continue
        x = m.group(2)
        indent = m.group(1)
        nxt = lines[i + 1]
        one = re.match("^" + indent + ONE_LINE.replace("{x}", re.escape(x)) + "$", nxt)
        head = one or re.match("^" + indent + HEAD.replace("{x}", re.escape(x)) + "$", nxt)
        if not head:
            continue
        push = "^" + indent + r"\s+" + re.escape(x) + r"\.push\(" + re.escape(head.group(1)) + r"\)\s*$"
        # одной строкой тело уже проверено; тремя — `for … {`, `X.push(v)`, `}` на двух следующих строках
        copied = bool(one) or (i + 2 < len(lines) and re.match(push, lines[i + 2]) and lines[i + 2].strip() != ""
                               and re.match("^" + indent + r"\}\s*$", lines[i + 3] if i + 3 < len(lines) else ""))
        if not copied:
            continue
        # последний комментарий или строка кода перед `mut`: пометка стоит строкой выше
        j = i - 1
        while j >= 0 and lines[j].strip() == "":
            j -= 1
        if j >= 0 and MARK.search(lines[j]) and lines[j].strip().startswith("//"):
            continue
        found.append((i + 1, "ручная копия списка `%s`: пишут `%s.clone()` или ставят `// copy-by-hand: <причина>` строкой выше" % (x, x)))
    return found


def extra(parser):
    parser.add_argument("--files", nargs="+")


def judge(source, args, rep):
    count = 0
    for entry in source.changed():
        if entry.mode == "160000" or not entry.path.endswith(".nv") or not entry.path.startswith(ROOTS):
            continue
        data = source.read(entry)
        if data is None:
            continue
        count += 1
        for line, desc in judge_text(data.decode("utf-8", "replace")):
            rep.add(entry.path, line, "manual-copy", desc)
    return guardlib.Outcome(count=count)


def run_files(args):
    """Режим образцов: указанные файлы с диска; код 1, если хоть одно нарушение."""
    guardlib.setup_io()
    total = 0
    out = []
    for path in args.files:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", "replace")
        for line, desc in judge_text(text):
            out.append("FAIL %s:%d: manual-copy: %s" % (path, line, desc))
            total += 1
    if total:
        out.append(guardlib.fail(GUARD, total))
    else:
        out.append(guardlib.ok(len(args.files), "файлов .nv"))
    sys.stdout.write("\n".join(out) + "\n")
    return 1 if total else 0


def main(argv=None):
    probe = guardlib.build_parser(extra, GUARD).parse_args(argv)
    if probe.files:
        return run_files(probe)
    return guardlib.run(GUARD, "файлов .nv", judge, argv=argv, extra=extra,
                        lost="нет ни одного .nv под %s" % ", ".join(ROOTS))


if __name__ == "__main__":
    sys.exit(main())
