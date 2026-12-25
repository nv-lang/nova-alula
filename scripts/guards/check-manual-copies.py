# -*- coding: utf-8 -*-
"""Страж ручных копий списков: список копирует `clone()`, а не цикл с `push`.

Зачем: копия списка, собранная руками (`mut out = []T.new()` и `for x in xs { out.push(x) }`), — это
    обход пункта 45 Oracle (`mut out = xs` на `ro` списке — `E_READONLY_COERCE`), который на 0.1.19 больше
    не нужен: `xs.clone()` компилируется и для параметра без `mut`, и для `ro` связывания, и даёт независимую
    копию. Ручная копия длиннее, тише расходует память на рост и прячет, что это копия; класс таких мест
    (74 в 0.36) убран за один проход, и страж не даёт ему вернуться.
Проверяет: в отслеживаемых файлах `.nv` (`src/`, `probes/`, `tools/`) нет ручной копии или дополнения списка в трёх формах:
    (а) `mut X = []T.new()` и сразу `for v in SRC { X.push(v) }`; (б) такой же цикл, что заполняет готовый список — параметр функции с `mut` (`dst.push(x)`);
    цикл, что заполняет список, сделанный выше в теле, страж пока не судит (их в пакете 102, это отдельный проход); (в) `while i < SRC.len() { X.push(SRC[i]) }` (с `i += 1` в теле) — копия по индексу. Тело цикла из одного
    `push` переменной цикла (или `SRC[i]`) на той же строке или на следующих строках до своей `}`. Форма не нарушение, когда
    последняя строка выше неё — комментарий с пометкой `copy-by-hand:` и причиной (так помечены копии из итератора `split`: у
    `SplitIter` нет `clone`). Режим `--files <файл>...` — указанные файлы с диска (так страж проверяют на образцах
    `scripts/guards/samples/manual-copies/` и его самопроверка).
Не проверяет: копии, в которых тело цикла делает что-то ещё (это не копия, а преобразование); копию по индексу с телом из иных строк; копии списков
    через `concat`, `map` и прочие функции стандартной библиотеки; смысл причины в пометке (её смотрит
    приёмка по diff).
Правило: замысел 0.36, раздел 5.1 (ручные циклы копирования в аудите стандартной библиотеки); пункт 45
    `spikes/env/README.md`.

Пометка-исключение одна: `// copy-by-hand: <причина>` строкой выше первой строки формы.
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


def marked_above(lines, i):
    """The last comment or line of code before the line `i` is the mark with a reason."""
    j = i - 1
    while j >= 0 and lines[j].strip() == "":
        j -= 1
    return j >= 0 and lines[j].strip().startswith("//") and MARK.search(lines[j]) is not None


def mut_params(lines, i):
    """The names declared `mut` in the parameters of the function the line `i` is in (its header is the nearest `fn` above)."""
    j = i
    while j >= 0 and not re.match(r"^(?:export )?fn \w", lines[j]):
        j -= 1
    if j < 0:
        return set()
    header = lines[j]
    while header.count("(") > header.count(")") and j + 1 < len(lines):
        j += 1
        header += " " + lines[j].strip()
    return set(re.findall(r"\bmut (\w+)", header))


def push_line(indent, x, v):
    return re.compile("^" + indent + r"\s+" + re.escape(x) + r"\.push\(" + re.escape(v) + r"\)\s*$")


def judge_text(text):
    """Нарушения одного текста: список (строка, описание). Три формы одной ручной работы:
    (а) новый список и цикл, что кладёт каждый элемент как он есть; (б) цикл, что только делает это в готовый список
    (`dst.push(x)` для параметра `dst`); (в) цикл `while` по индексу, что кладёт `src[i]` как он есть."""
    lines = text.split("\n")
    found = []
    why = "ручная копия или дополнение списка: пишут `%s.clone()`, `%s.append(другой список)` или `%s.extend(итератор)`, либо ставят `// copy-by-hand: <причина>` строкой выше"
    i = 0
    while i < len(lines):
        line = lines[i]
        # (а) `mut X = []T.new()` и следом цикл
        m = EMPTY.match(line)
        if m and i + 1 < len(lines):
            x, indent = m.group(2), m.group(1)
            nxt = lines[i + 1]
            one = re.match("^" + indent + ONE_LINE.replace("{x}", re.escape(x)) + "$", nxt)
            head = one or re.match("^" + indent + HEAD.replace("{x}", re.escape(x)) + "$", nxt)
            if head:
                v = head.group(1)
                if one:
                    shape, end = 2, i + 2
                elif (i + 3 < len(lines) and push_line(indent, x, v).match(lines[i + 2]) is not None
                      and re.match("^" + indent + r"\}\s*$", lines[i + 3]) is not None):
                    shape, end = 4, i + 4
                else:
                    shape, end = 0, i + 1
                if shape:
                    if not marked_above(lines, i):
                        found.append((i + 1, "manual-copy", why % (x, x, x)))
                    i = end
                    continue
        # (б) цикл `for v in SRC { X.push(v) }` одной строкой или в три строки
        m = re.match(r"^(\s*)for (\w+) in ([^\n{}]+?) \{ (\w+)\.push\(\2\) \}\s*$", line)
        if m and m.group(4) in mut_params(lines, i):
            if not marked_above(lines, i):
                found.append((i + 1, "manual-copy", why % (m.group(4), m.group(4), m.group(4))))
            i += 1
            continue
        m = re.match(r"^(\s*)for (\w+) in ([^\n{}]+?) \{\s*$", line)
        if m and i + 2 < len(lines) and push_line(m.group(1), r"\w+", m.group(2)).match(lines[i + 1]) is not None \
                and re.match("^" + m.group(1) + r"\}\s*$", lines[i + 2]) is not None:
            x = re.match(r"^\s*(\w+)\.push\(", lines[i + 1]).group(1)
            if x in mut_params(lines, i) and not marked_above(lines, i):
                found.append((i + 1, "manual-copy", why % (x, x, x)))
            i += 3
            continue
        # (в) `while i < SRC.len() { X.push(SRC[i]) }` одной строкой или в четыре строки
        m = re.match(r"^(\s*)while (\w+) < ([\w.\[\]]+)\.len\(\) \{ (?:(\w+)\.push\(\3\[\2\]\); \2 \+= 1|\2 \+= 1; (\w+)\.push\(\3\[\2\]\)) \}\s*$", line)
        if m:
            x = m.group(4) or m.group(5)
            if not marked_above(lines, i):
                found.append((i + 1, "manual-copy", why % (x, x, x)))
            i += 1
            continue
        m = re.match(r"^(\s*)while (\w+) < ([\w.\[\]]+)\.len\(\) \{\s*$", line)
        if m and i + 3 < len(lines):
            k, src = m.group(2), m.group(3)
            if (re.match("^" + m.group(1) + r"\s+(\w+)\.push\(" + re.escape(src) + r"\[" + re.escape(k) + r"\]\)\s*$", lines[i + 1])
                    and re.match("^" + m.group(1) + r"\s+" + re.escape(k) + r" \+= 1\s*$", lines[i + 2])
                    and re.match("^" + m.group(1) + r"\}\s*$", lines[i + 3])):
                x = re.match(r"^\s*(\w+)\.push\(", lines[i + 1]).group(1)
                if not marked_above(lines, i):
                    found.append((i + 1, "manual-copy", why % (x, x, x)))
                i += 4
                continue
        i += 1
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
        for line, rule, desc in judge_text(data.decode("utf-8", "replace")):
            rep.add(entry.path, line, rule, desc)
    return guardlib.Outcome(count=count)


def run_files(args):
    """Режим образцов: указанные файлы с диска; код 1, если хоть одно нарушение."""
    guardlib.setup_io()
    total = 0
    out = []
    for path in args.files:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", "replace")
        for line, rule, desc in judge_text(text):
            out.append("FAIL %s:%d: %s: %s" % (path, line, rule, desc))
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
