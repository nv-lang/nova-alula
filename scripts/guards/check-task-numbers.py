"""Проверка всех карточек и реестра Алулы, включая неизменённые цели ссылок."""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import guardlib

INDEX = "docs/tasks.md"
CARD = re.compile(r"docs/tasks/([0-9]{3,})-[a-z0-9]+(?:-[a-z0-9]+)*(?:\.ru|\.en)?\.md")
FIELDS = ("Статус", "Цель", "Целевой релиз", "Критерии приёмки")


def judge(source, args, rep):
    cards = {}
    registry = ""
    for entry in source.entries():
        path = entry.path
        if path != INDEX and not re.fullmatch(r"docs/tasks/[^/]+\.[mM][dD]", path):
            continue
        if entry.mode not in ("100644", "100755"):
            rep.add(path, 1, "task-file", "нужен обычный файл")
            continue
        data = source.read(entry)
        if data is None:
            continue
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            rep.add(path, 1, "task-file", "нужен UTF-8")
            continue
        if path == INDEX:
            registry = text
            continue
        match = CARD.fullmatch(path)
        if not match or match[1] == "000" or len(match[1]) > 3 and match[1].startswith("0"):
            rep.add(path, 1, "task-number", "ожидается NNN-name[.ru|.en].md")
            continue
        number = match[1]
        if number in cards:
            rep.add(path, 1, "task-duplicate", "номер занят: " + cards[number])
        cards[number] = path
        title, _, rest = text.partition("\n")
        if not re.fullmatch(r"# Задача " + number + r"\. \S.*", title.rstrip()):
            rep.add(path, 1, "task-title", "нужен заголовок «# Задача %s. Название»" % number)
        header = rest.lstrip().splitlines()
        for i, field in enumerate(FIELDS):
            if i >= len(header) or not re.fullmatch("- " + field + r":[ \t]+\S.*", header[i]):
                rep.add(path, i + 3, "task-field", "нужно поле «%s»" % field)
    registered = set()
    for line, row in enumerate(registry.splitlines(), 1):
        if "](tasks/" not in row:
            continue
        link = re.fullmatch(r"- \[([0-9]+)\. [^\]]+\]\((tasks/[^)]+)\)", row)
        if not link or cards.get(link[1]) != "docs/" + link[2] or link[1] in registered:
            rep.add(INDEX, line, "task-link", "неверная или повторная ссылка на карточку")
        else:
            registered.add(link[1])
    for number in sorted(cards.keys() - registered):
        rep.add(cards[number], 1, "task-index", "нет ссылки в " + INDEX)
    if not cards:
        rep.add(INDEX, 1, "task-index", "нет карточек")
    return len(cards)


if __name__ == "__main__":
    sys.exit(guardlib.run("check-task-numbers", "карточек Алулы", judge))
