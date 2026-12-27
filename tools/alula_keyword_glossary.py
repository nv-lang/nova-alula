"""Словарь Методики, транслитерация и построение имён по словарю."""

import hashlib
import re


NORMATIVE_TABLES = ['2.%d' % i for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 16)]  # разделы-таблицы словаря; 2.10 — записи


LATIN = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')

# Транслитерация (спецификация, 1а, AL-53): строчная буква кириллицы -> латиница; ъ и ь опускаются.
TRANSLIT = {'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e', 'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y',
            'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ф': 'f',
            'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch', 'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya'}


def dictionary_pairs(text):
    """Нормативная часть словаря (спецификация, 1а, AL-62): пары «русское -> английское» в порядке файла — строки таблиц
    разделов 2.1–2.9, 2.11, 2.12, 2.16 (`| `рус` | `англ` | …`) и записи `` `рус` → `англ` `` раздела 2.10."""
    pairs, sec = [], None
    for line in text.replace('\r\n', '\n').split('\n'):
        m = re.match(r'^#{2,4} (\d+(?:\.\d+)*)\.? ', line)
        if m:
            sec = m.group(1)
            continue
        if sec in NORMATIVE_TABLES:
            pairs += re.findall(r'^\| `([^`]+)` \| `([^`]+)` \|', line)
        elif sec == '2.10':
            pairs += re.findall(r'`([^`]+)` → `([^`]+)`', line)
    return pairs


def dictionary_hash(text):
    """Хеш словаря: первые 12 знаков SHA-256 строк `рус → англ` нормативной части, соединённых LF (без LF в конце), UTF-8."""
    body = '\n'.join('%s → %s' % p for p in dictionary_pairs(text))
    return hashlib.sha256(body.encode('utf-8')).hexdigest()[:12]


def load_glossary(text):
    """Словарь «русское имя -> английское» (1а, AL-53): нормативная часть (`dictionary_pairs`); имя, которому она даёт два
    разных английских имени, в поиск не входит. Возвращает (словарь, версия словаря из шапки или None)."""
    m = re.search(r'\*\*Версия словаря: (\d+)', text)
    seen = {}
    for ru, en in dictionary_pairs(text):
        seen.setdefault(ru, set()).add(en)
    return {ru: next(iter(en)) for ru, en in seen.items() if len(en) == 1}, (int(m.group(1)) if m else None)


def translit(word):
    """Побуквенная транслитерация; заглавная буква даёт латиницу с заглавной первой буквой (`Ж` -> `Zh`); латиница и цифры — как есть."""
    out = ''
    for ch in word:
        low = ch.lower()
        if low in TRANSLIT:
            t = TRANSLIT[low]
            out += (t[:1].upper() + t[1:]) if ch != low else t
        else:
            out += ch
    return out


def words_of(name):
    """Слова имени: части между `_` и пробелами."""
    return [w for w in re.split(r'[_ ]+', name) if w]


def mixed_words(name):
    """Слова имени, где смешаны кириллица и латиница (AL-59)."""
    return [w for w in words_of(name)
            if any('Ѐ' <= c <= 'ӿ' for c in w) and any(c.isascii() and c.isalpha() for c in w)]


def auto_name(name, pascal, gloss):
    """Автоматическое JSON-имя (1а, AL-53). `pascal` — имя-тип (состояние, тип, вариант, элемент перечисления): слова склеиваются,
    каждое с заглавной буквы (`ХОД_АГЕНТА` -> `KhodAgenta`); иначе имя-значение (данное, поле входа, поле, сигнал и его поле,
    примитив, имя настройки вратаря): слова строчными через `_` (`оставить правку` -> `ostavit_pravku`).
    Каждое слово транслитерируется отдельно, латинское слово остаётся (`запрос_Agent` -> `ZaprosAgent`, AL-59)."""
    if LATIN.match(name):
        return name
    if name in gloss:
        return gloss[name]
    words = words_of(name)
    if pascal:
        out = ''
        for w in words:
            if not any(c.islower() for c in w):  # слово заглавными (`ХОД`, `В3`): все буквы, кроме первой, — строчные
                w = w[:1] + w[1:].lower()
            t = translit(w)
            out += t[:1].upper() + t[1:]
        return out
    return '_'.join(translit(w.lower()) for w in words)
