#!/usr/bin/env python3
"""Отдельный прогон лимита в 1000 физических строк для всех отслеживаемых текстов.

Запуск: python3 scripts/guards/guard-file-size.py [--root DIR] [--index | --commit SHA].
По умолчанию читается рабочая копия. --index и --commit проверяют весь снимок.
Текстовые пути определяются по общему списку бинарных расширений стражей.
Физическая строка заканчивается LF (в том числе CRLF) или концом файла.
"""
import hashlib
import pathlib
import stat
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "lib"))

import guardlib

LIMIT = 1000

# (точный путь в репозитории, SHA-256 исходных байтов, ссылка на источник оригинала).
# Здесь перечисляются только подтверждённые архивные оригиналы.
ARCHIVAL_ORIGINALS = ()


def physical_lines(data):
    return data.count(b"\n") + int(bool(data) and not data.endswith(b"\n"))


def read_regular(source, entry):
    if source.mode != "tree":
        return source.read(entry)
    path = pathlib.Path(source.root, entry.path)
    try:
        if stat.S_ISREG(path.lstat().st_mode):
            return path.read_bytes()
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise guardlib.Unavailable("не удалось прочитать %s: %s" % (entry.path, exc))
    return None


def judge(source, args, report):
    entries = {entry.path: entry for entry in source.entries() if entry.mode.startswith("100")}
    archives = set()
    for path, digest, origin in ARCHIVAL_ORIGINALS:
        if path in archives or not origin.strip():
            report.add(path, None, "архив", "повтор пути или отсутствует источник оригинала")
            continue
        archives.add(path)
        entry = entries.get(path)
        data = read_regular(source, entry) if entry else None
        if data is None or hashlib.sha256(data).hexdigest() != digest:
            report.add(path, None, "архив", "отсутствует или изменён оригинал (%s)" % origin)

    count = 0
    for path, entry in sorted(entries.items()):
        ext = pathlib.PurePosixPath(path).suffix.lower().lstrip(".")
        if path in archives or ext in guardlib.BINARY_EXT:
            continue
        data = read_regular(source, entry)
        if data is None:
            if source.mode != "tree":
                report.add(path, None, "размер", "не удалось прочитать отслеживаемый файл")
            continue
        count += 1
        lines = physical_lines(data)
        if lines > LIMIT:
            report.add(path, None, "размер", "%d физических строк, предел %d" % (lines, LIMIT))
    return count + len(archives) or guardlib.Outcome(nothing="нет отслеживаемых текстов")


if __name__ == "__main__":
    sys.exit(guardlib.run("размер файлов", "текстовых файлов", judge))
