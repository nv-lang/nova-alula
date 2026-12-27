"""Проверки форм выражений 2.20–2.22, заголовков и таблиц образцов."""

import re

from alula_keyword_expressions import (
    CELL_PIPE, DEF_NAME, DefHeader, EXTERNAL_226, EXTERNAL_SECTIONS, OLD_DEF_HEAD,
    OLD_INCLUDE, WORD_CH, block_close, code_segments, comment_at, event_cells, mask_strings,
    outside_strings, scan_top, split_top, string_end, strip_comment, word_at,
)


# прежняя альтернатива `выбор` по варианту с полями `Вар(поле, …) =>` (до 2.20, AL-82): имя варианта с заглавной
# (правило регистра, AL-64) или `Тип.Вар`, круглые скобки без вложенных, затем `=>`, `|` (в ячейке `\|`) или страж
OLD_ALT = re.compile(r'(?<![\w.])((?:\w+\.)?[A-ZА-ЯЁ]\w*)\s*\([^()]*\)\s*(?:=>|\\?\||(?:если|if)(?!\w))')
JSON_PARENS = re.compile(r' \([A-Za-z_][A-Za-z0-9_]*\)')  # скобки JSON-имени `имя (X)` (AL-60; их ловит проверка 5)
V220_MSG = {
    'SIG': 'сигнал с полями объявляется в фигурных скобках: `%s { поле Тип, … }`, а не `%s(…)` (AL-82)',
    'ALT': 'альтернатива `выбор` по варианту с полями пишется в фигурных скобках: `%s { поле, поле: имя } =>`, а не `%s(…)` (AL-82)',
}


def check_v220(text, name, lang):
    """Прежняя запись до 2.20 (AL-82): объявление сигнала с полями в круглых скобках в столбце «сигналы» таблицы
    «Сторон» и альтернатива `выбор` по варианту с полями в круглых скобках в участках кода (`code_segments`)."""
    parties = 'Стороны' if lang == 'ru' else 'Parties'
    col = 'сигналы' if lang == 'ru' else 'signals'
    errs, sec, in_code, header = [], None, False, None
    for n, line in enumerate(text.split('\n'), 1):
        if line.startswith('```'):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = re.match(r'^## (\S+)', line)
        if m:
            sec, header = m.group(1), None
            continue
        if not line.startswith('|'):
            header = None
            continue
        if re.match(r'^\|[-:| ]+\|\s*$', line):
            continue
        cells = [c.strip() for c in CELL_PIPE.split(line.strip())[1:-1]]
        if header is None:
            header = cells
            continue
        if sec != parties or col not in header or len(cells) <= header.index(col):
            continue
        for sig in split_top(cells[header.index(col)]):
            m = re.match(r'^([^({]+?)\s*\(', JSON_PARENS.sub('', sig))  # скобка сразу после имени сигнала, не внутри полей
            if m:
                nm = m.group(1).strip()
                errs.append('%s:%d: %s' % (name, n, V220_MSG['SIG'] % (nm, nm)))
    for first, seg in code_segments(text):
        outside = set(outside_strings(seg))
        for m in OLD_ALT.finditer(seg):
            if m.start() in outside:
                e = '%s:%d: %s' % (name, first + seg.count('\n', 0, m.start()) + 1, V220_MSG['ALT'] % (m.group(1), m.group(1)))
                if e not in errs:
                    errs.append(e)
    return errs


RANGE_SPACE = re.compile(r'(?<!\.)\.\.(?!\.)(?:\s+=(?![=>])|==)')  # `a.. =b`, `a..==b`: `..=` пишется слитно (AL-86)
BLOCK_WORDS = ('то', 'иначе', 'then', 'else')  # после этих слов `{` — ветка (блок), а не литерал записи
V221_MSG = {
    'DEF': 'функция объявляется словом `%s`, а не `%s` (AL-83)',
    'INCLUDE': 'строка подключения файла функций — `%s:`, а не `%s:` (AL-83)',
    'ARROW_BLOCK': 'тело-блок функции пишется без `=>`: `-> Тип { … }`; после `=>` — одно выражение, не блок (AL-84)',
    'EMPTY_BODY': 'тело-блок функции не пуст: последним в нём стоит выражение — значение функции (AL-84)',
    'DICT': 'литерал словаря пишется в квадратных скобках `[ключ: значение]`, а не `{ключ: значение}` (AL-85)',
    'EMPTY_DICT': '`{}` — не литерал: пустой словарь пишется `[]`, пустого блока нет (AL-85)',
    'RANGE_EQ': 'включающий диапазон пишется слитно: `a..=b` (AL-86)',
}


def old_dict(seg):
    """Прежний литерал словаря в фигурных скобках (до 2.21, AL-85) в участке кода: позиции `{`, перед которой нет имени
    (литерал записи или варианта `Тип {`, образец `Вар {`, тело `для каждого`, `выбор x {`; ветки `то`/`иначе` — не имя),
    и внутри которой до первого `;` или закрывающей `}` на глубине 0 стоит `:`, а в начале нет `...` (копия записи);
    пустые `{}` — тоже. Строковые литералы пропускаются."""
    out = []
    for i in outside_strings(seg):
        if seg[i] != '{':
            continue
        before = seg[:i].rstrip()
        m = re.search(r'(\w+)$', before)
        if m and m.group(1) not in BLOCK_WORDS:
            continue
        if before.endswith('$'):  # вставка `${…}` в литерале (на случай незакрытого литерала)
            continue
        x = block_close(seg, i)
        body = seg[i + 1:x]
        if not body.strip():
            out.append((i, 'EMPTY_DICT'))
            continue
        if body.lstrip().startswith('...'):
            continue
        c = scan_top(seg, i + 1, lambda s, j: s[j] in ':;')
        if 0 <= c < x and seg[c] == ':':
            out.append((i, 'DICT'))
    return out


def check_v221(text, name, lang):
    """Прежняя запись до 2.21 (AL-83…AL-86): в блоке кода — объявление словом `определение`/`define` и строка подключения
    `определения:`/`definitions:` (AL-83); `=> {` после заголовка функции (AL-84, `DefHeader`); в участках кода
    (`code_segments`) — литерал словаря и пустой словарь в фигурных скобках (AL-85, `old_dict`), `..` с пробелом перед
    `=` и `..==` (AL-86)."""
    word = 'функция' if lang == 'ru' else 'fn'
    inc = 'функции' if lang == 'ru' else 'functions'
    errs, in_code, header = [], False, DefHeader()
    for n, line in enumerate(text.split('\n'), 1):
        if line.startswith('```'):
            in_code = not in_code
            header.reset()
            continue
        if not in_code and line.startswith('## '):
            header.functions = strip_comment(line[3:]).strip() in ('Функции', 'Functions')
            header.ext_section = strip_comment(line[3:]).strip() in EXTERNAL_SECTIONS
        m = OLD_INCLUDE.match(strip_comment(line))  # в блоке кода (до 2.26) и строкой раздела `## Подключения` (2.26: подключения без блока кода)
        if m:
            errs.append('%s:%d: %s' % (name, n, V221_MSG['INCLUDE'] % (inc, line.split(':')[0].strip())))
        if not in_code:
            continue
        line = strip_comment(line)  # комментарий `//` (AL-90)
        m = OLD_DEF_HEAD.match(line)
        if m:
            errs.append('%s:%d: %s' % (name, n, V221_MSG['DEF'] % (word, line.split()[0])))
        if header.line(line)[2]:
            errs.append('%s:%d: %s' % (name, n, V221_MSG['ARROW_BLOCK']))
        if header.empty_block:
            errs.append('%s:%d: %s' % (name, n, V221_MSG['EMPTY_BODY']))
    for first, seg in code_segments(text):
        found = old_dict(seg)
        outside = set(outside_strings(seg))
        found += [(m.start(), 'RANGE_EQ') for m in RANGE_SPACE.finditer(seg) if m.start() in outside]
        for pos, label in sorted(found):
            e = '%s:%d: %s' % (name, first + seg.count('\n', 0, pos) + 1, V221_MSG[label])
            if e not in errs:
                errs.append(e)
    return errs


MATCH_WORDS = ('выбор', 'match')
ENUM_DECL = re.compile(r'^\s*(?:(?:тип|type)\s+)?\S+\s+(?:перечисление|enum)(?!\S)(.*)$')  # `Имя перечисление …` (AL-99), отступ допустим
OLD_DECL = re.compile(r'^\s*(?:перечисление|вариант|enum|variant)\s')  # прежние объявления без `тип` (до AL-99)
IN_WORD_RU = re.compile(r'(?<![\w.])in(?!\w)')  # знак `in` в русском файле (с AL-100 — `в`)
IN_WORD_EN = re.compile(r'(?<![\w.])в(?!\w)')  # русский знак `в` в коде английского файла (там — `in`, AL-100)
TYPE_EQ = re.compile(r'^\s*(?:тип|type)\s+[^\s{=]+\s*=(?![=>])')  # `Имя = …`: после имени типа `=` нет (AL-89, AL-99)
DECL_START = re.compile(r'^\s*(?:тип|type|функция|fn|перечисление|вариант|enum|variant|определение|define)\s')


def empty_forms(s):
    """Есть ли пустая форма в списке форм через `|` (`А | | Б`, `|` без имени; AL-99)."""
    depth, cur, parts, q = 0, '', [], False
    for ch in s:
        if ch == '"':
            q = not q
        if not q and ch in '([{':
            depth += 1
        elif not q and ch in ')]}':
            depth -= 1
        if ch == '|' and depth == 0 and not q:
            parts.append(cur)
            cur = ''
        else:
            cur += ch
    parts.append(cur)
    return any(not p.strip() for p in parts)
ONE_LINE_MAX = 100  # однострочное перечисление: только голые имена форм и не длиннее 100 знаков (AL-99)
INCLUDE_ANY = re.compile(r'^\s*(?:функции|functions|определения|definitions):')  # строка подключения: хеш — не число
FOR_EACH = re.compile(r'(?<!\w)for\s+each(?!\w)')  # английский цикл до 2.22 (с 2.22 — `for x in xs`, AL-94)
# слова типов до 2.22: английские `text`, `float` (с 2.22 — `str`, `f64`, AL-94) и русские `текст`, `дробное` (с 2.22 —
# `строка`, `вещественное`, AL-95, AL-96)
OLD_TYPE_WORD = {'en': re.compile(r'(?<![\w.$])(text|float)(?![\w(])'), 'ru': re.compile(r'(?<![\w.$])(текст|дробное)(?![\w(])')}
NEW_TYPE_WORD = {'text': 'str', 'float': 'f64', 'текст': 'строка', 'дробное': 'вещественное'}
OLD_CALL_RU = re.compile(r'(?<![\w.])(текст|дробное)\s*\(')  # прежние функции каталога (с 2.22 — `строка(x)`, `вещественное(x)`)
OLD_LOOP_RU = re.compile(r'(?<!\w)для\s+(?:каждого(?!\w)|\w+\s+в(?!\w))')  # `для каждого`, `для x в xs` (с 2.22 — `для x из xs`, AL-97)
TYPE_COLUMNS = {'type', 'result', 'тип', 'результат'}  # ячейка — тип целиком
TYPE_COL = {'en': {'parameters': 'parameters', 'kind': 'kind', 'signals': 'signals', 'Types': 'Types'},
            'ru': {'parameters': 'параметры', 'kind': 'вид', 'signals': 'сигналы', 'Types': 'Типы'}}
V222_MSG = {
    'BRANCH_SEMI': 'ветки `выбор` разделяет перевод строки (многострочный `выбор`) или `,` (на одной строке), а не `;` (AL-87; как D452 Новы)',
    'BRANCH_TRAIL': 'после последней ветки однострочного `выбор` запятой нет (AL-87; как D452 Новы)',
    'BRANCH_EOL': 'в многострочном `выбор` ветки разделяет перевод строки: `,` в конце строки ветки — ошибка (AL-87; как D452 Новы)',
    'BRANCH_MIX': 'многострочный `выбор`: `{` в конце строки заголовка, каждая ветка — своей строкой, `}` — своей строкой; две ветки на одной строке многострочного `выбор` — ошибка (AL-87; как D452 Новы)',
    'DECL_OLD': 'перечисление объявляется `Имя перечисление Эл | Эл` (`Name enum El | El`), в том числе с полями у форм; слов `вариант`/`variant` и объявления `перечисление Имя …` без `тип` нет (AL-99)',
    'ENUM_LEAD': 'однострочное перечисление пишется без `|` перед первой формой: `Имя перечисление А | Б` (AL-99, как D406 Новы)',
    'ENUM_MULTI': 'многострочное перечисление: заголовок `Имя перечисление` без форм, затем каждая форма — строкой, начатой `|` (отступ свободен; между формами допустимы пустые строки и строки-комментарии `//`; AL-99, как D406 Новы)',
    'ENUM_MIXED': 'у перечисления либо значения элементов (`Эл = "значение"`), либо поля форм (`Эл { поле Тип }`), не то и другое (AL-99)',
    'IN_RU': 'знак принадлежности в русском файле — `в`: `причина в […]` (AL-100)',
    'IN_EN': 'знак принадлежности в английском файле — `in`: `reason in […]` (AL-100)',
    'TYPE_EQ': 'после имени типа `=` нет: `Имя перечисление А | Б`, `Имя { поле T }` (`Name enum A | B`; AL-89, AL-99)',
    'ENUM_EMPTY': 'у перечисления нет форм: `Имя перечисление` без форм в заголовке и без строк `| Эл` после него (AL-99)',
    'ENUM_EMPTY_FORM': 'пустая форма перечисления: между знаками `|` и после `|` стоит имя формы (AL-99)',
    'ENUM_ONELINE': 'однострочное перечисление — только голые имена форм (без значений и полей) и не длиннее 100 знаков; иначе заголовок `Имя перечисление` и по строке `| Эл = "значение"` на форму (AL-99)',
    'ENUM_VALUE': 'значение элемента перечисления пишется через `=`: `Эл = "значение"` (AL-89)',
    'COMMENT': 'комментарий `//` — только в блоке кода и после заголовка `##`/`###`; в ячейке кода таблицы, ячейке события и строке-ключе `//` вне литерала — ошибка (в столбцах прозы — текст; AL-90)',
    'NUM': 'числовой литерал: `_` — только между цифрами, после `e` — цифры, к литералу не примыкает буква (`1_000`, `1e-7`; AL-91)',
    'ESC': 'escape в текстовом литерале — только `\\"`, `\\\\`, `\\$`, `\\n`, `\\t`, `\\r`, `\\0`, `\\u{HEX}` (AL-92)',
    'FOR_EACH': 'английский цикл пишется `for x in xs { … }`, слова `each` нет (AL-94)',
    'LOOP_RU': 'цикл пишется `для x из xs { … }`: слов `каждого` и `в` у цикла нет (AL-97)',
    'CALL_RU': 'функция каталога с 2.22 — `%s(x)`, а не `%s(x)` (AL-95, AL-96)',
    'TYPE': 'слово типа `%s` с 2.22 — `%s` (AL-94…AL-96)',
}


def branch_sep_errors(seg):
    """Разделители веток `выбор`/`match` в участке кода (AL-87, как D452 Новы): `;` на глубине 0 внутри фигурных скобок
    `выбор` — ошибка (`;` внутри блока ветки `=> { … }` глубже и не в счёт). Однострочный `выбор` (перевода строки на
    глубине 0 внутри скобок нет; ячейка таблицы всегда такая): ветки через `,`, `,` перед закрывающей `}` — ошибка.
    Многострочный `выбор`: ветки разделяет перевод строки; `,` в конце строки ветки — ошибка; `,` на глубине 0 с веткой
    после неё на той же строке, ветка на строке `{` или перед `}` — ошибка (несколько веток на строке не смешиваются)."""
    out = []
    for i in outside_strings(seg):
        if not any(word_at(seg, i, w) for w in MATCH_WORDS):
            continue
        b = scan_top(seg, i, lambda s, j: s[j] == '{')
        if b < 0 or seg[b] != '{':
            continue
        x = block_close(seg, b)
        nl = scan_top(seg, b + 1, lambda s, j: s[j] == '\n')
        multi = 0 <= nl < x
        pos = b + 1
        while True:
            c = scan_top(seg, pos, lambda s, j: s[j] in ';,')
            if c < 0 or c >= x:
                break
            if seg[c] == ';':
                out.append((c, 'BRANCH_SEMI'))
            elif multi:
                eol = seg.find('\n', c)
                out.append((c, 'BRANCH_EOL' if not seg[c + 1:eol if eol >= 0 else len(seg)].strip() else 'BRANCH_MIX'))
            pos = c + 1
        if multi:
            if seg[b + 1:nl].strip() or seg[seg.rfind('\n', 0, x) + 1:x].strip():
                out.append((b, 'BRANCH_MIX'))
        elif seg[b + 1:x].rstrip().endswith(','):
            out.append((b, 'BRANCH_TRAIL'))
    return out


def decimal_run_end(s, i):
    """Конец десятичной цифры-цепочки с позиции i (D44 Новы): `_` входит, только если стоит между двумя цифрами."""
    k = i
    while k < len(s) and (s[k] in '0123456789' or (s[k] == '_' and k > i and k + 1 < len(s) and s[k + 1] in '0123456789')):
        k += 1
    return k


def number_errors(seg):
    """Числовые литералы участка кода (AL-91, D44 Новы, лексер `novac/src/lex/lex.nv`): целая часть `1_000`; дробная — `.`
    и цифра сразу после точки (`1..п` — `1`, `..`, `п`; `1.` без цифры — не дробное); порядок `e`/`E`, знак, цифры; литерал,
    к которому примыкает буква, цифра или `_` (`1__0`, `1_`, `1_e5`, `1e`, `1.5_`, `0x1F`), — ошибка. Цифры внутри имени
    (`В3`) и поле кортежа после точки (`к.0`) не читаются; строковые литералы пропускаются."""
    out, outside, i = [], set(outside_strings(seg)), 0
    while i < len(seg):
        if i not in outside or seg[i] not in '0123456789':
            i += 1
            continue
        prev = seg[i - 1] if i else ' '
        if WORD_CH.match(prev) or (prev == '.' and not (i >= 2 and seg[i - 2] == '.')):
            while i < len(seg) and WORD_CH.match(seg[i]):  # цифры имени или поле кортежа `к.0`
                i += 1
            continue
        j = decimal_run_end(seg, i)
        if seg.startswith('.', j) and j + 1 < len(seg) and seg[j + 1] in '0123456789':
            j = decimal_run_end(seg, j + 1)
        if j < len(seg) and seg[j] in 'eE':
            k = j + 1 + (1 if seg[j + 1:j + 2] in ('+', '-') and seg[j + 1:j + 2] != '' else 0)
            if k < len(seg) and seg[k] in '0123456789':
                j = decimal_run_end(seg, k)
        if j < len(seg) and WORD_CH.match(seg[j]):
            out.append((i, 'NUM'))
            while j < len(seg) and WORD_CH.match(seg[j]):
                j += 1
        i = j
    return out


def field_types(body):
    """Типы в списке объявлений `имя тип, имя тип` (поля, параметры): то, что стоит после первого пробела."""
    out = []
    for f in split_top(body):
        parts = f.strip().split(None, 1)
        if len(parts) == 2:
            out.append(parts[1])
    return out


def old_type_words(text, lang='en'):
    """Прежние слова типов в позиции типа: (номер строки, слово); английский файл — `text`/`float` (AL-94), русский —
    `текст`/`дробное` (AL-95, AL-96). Позиции: тип поля в фигурных скобках блока `## Types`/`## Типы`; параметры и тип
    результата заголовка `fn`/`функция`; ячейки столбцов `type`/`тип`, `result`/`результат`; тип параметра в столбце
    `parameters`/`параметры` (через `;`); параметры вида стороны в столбце `kind`/`вид`; поля сигналов в столбце
    `signals`/`сигналы`. Функции каталога (`text(x)`; русские вызовы ловит `OLD_CALL_RU`) и имена полей и данных `text`/`текст`
    не ловятся."""
    cols = TYPE_COL[lang]
    out, sec, in_code, header = [], None, False, None

    def scan(n, s):
        for m in OLD_TYPE_WORD[lang].finditer(mask_strings(s)):
            out.append((n, m.group(1)))

    for n, line in enumerate(text.split('\n'), 1):
        if line.startswith('```'):
            in_code = not in_code
            continue
        if in_code:
            line = mask_strings(strip_comment(line))
            if sec == cols['Types']:
                for body in re.findall(r'\{([^{}]*)\}', line):
                    for t in field_types(body):
                        scan(n, t)
            m = DEF_NAME.match(line) or re.match(r'^\s*(?:внешняя|external)\s+(?:функция|fn)\s+([^\s(]+)\s*\(', line) or (EXTERNAL_226.match(line) if sec in ('Внешние', 'External', 'Инструменты', 'Tools', 'Функции', 'Functions') else None)  # и объявление внешней функции (AL-123; 2.26 — без слов, AL-142)
            if m:
                open_ = line.index('(', m.end() - 1)
                close = block_close(line, open_)
                for t in field_types(line[open_ + 1:close]):
                    scan(n, t)
                r = re.match(r'\s*(?:(?:изменчивая|действующая|volatile|acting)\s+)?->\s*(.*?)\s*(?:=>|\{|$)', line[close + 1:])
                if r:
                    scan(n, r.group(1))
            continue
        m = re.match(r'^## (\S+)', line)
        if m:
            sec, header = m.group(1), None
            continue
        if not line.startswith('|'):
            header = None
            continue
        if re.match(r'^\|[-:| ]+\|\s*$', line):
            continue
        cells = [c.strip() for c in CELL_PIPE.split(line.strip())[1:-1]]
        if header is None:
            header = cells
            continue
        for col, cell in zip(header, cells):
            if col in TYPE_COLUMNS:
                scan(n, cell)
            elif col == cols['parameters']:
                for p in cell.split(';'):
                    for t in field_types(p):
                        scan(n, t)
            elif col == cols['kind']:
                for body in re.findall(r'\(([^()]*)\)', cell):
                    for t in field_types(body):
                        scan(n, t)
            elif col == cols['signals']:
                for body in re.findall(r'\{([^{}]*)\}', cell):
                    for t in field_types(body):
                        scan(n, t)
    return out


def check_v222(text, name, lang):
    """Прежняя запись до 2.22 (AL-87…AL-94): `;` между ветками и `,` после последней ветки `выбор` (AL-87); `=` после имени
    перечисления и значение элемента без `=` (AL-89); `//` вне блока кода (AL-90); числовой литерал, к которому примыкает
    буква, цифра или `_` (AL-91); escape вне закрытого списка (AL-92); в английском файле — `for each` и слова типов
    `text`/`float` (AL-94). Голые имена (AL-88) — проверка типов переводчика продукта, здесь не проверяются."""
    found = []  # (номер строки с 0, позиция в участке, участок, метка)
    lines = text.split('\n')
    # enum: [строка заголовка, есть ли формы в заголовке, формы, были ли строки форм, длина заголовка]
    in_code, enum = False, None

    def close_enum():
        if not enum:
            return
        if not enum[2]:
            found.append((enum[0], 0, lines[enum[0]], 'ENUM_EMPTY'))
        fields = any('{' in f for f in enum[2])
        values = any(re.search(r'=\s*"', f) for f in enum[2])
        if fields and values:
            found.append((enum[0], 0, lines[enum[0]], 'ENUM_MIXED'))
        if enum[1] and not enum[3] and (fields or values or enum[4] > ONE_LINE_MAX):
            found.append((enum[0], 0, lines[enum[0]], 'ENUM_ONELINE'))

    for n, line in enumerate(lines):
        if line.startswith('```'):
            close_enum()
            in_code, enum = not in_code, None
            continue
        if not in_code:
            continue
        line = strip_comment(line).rstrip()
        in_enum = False
        if OLD_DECL.match(line):
            found.append((n, 0, line, 'DECL_OLD'))
        if TYPE_EQ.match(line):
            found.append((n, 0, line, 'TYPE_EQ'))
        m = ENUM_DECL.match(line)
        if m:
            close_enum()
            rest = m.group(1).strip()
            if rest.startswith('=') and not rest.startswith('=='):
                found.append((n, 0, line, 'TYPE_EQ'))
                rest = rest[1:].strip()
            if rest.startswith('|'):
                found.append((n, 0, line, 'ENUM_LEAD'))
                rest = rest[1:]
            if rest and empty_forms(rest):
                found.append((n, 0, line, 'ENUM_EMPTY_FORM'))
            enum = [n, bool(rest), split_top(rest, '|') if rest else [], False, len(line)]
            in_enum = True
        elif enum and re.match(r'^\s*\|', line):  # строка формы, отступ свободен (AL-99)
            if enum[1] and not enum[3]:
                found.append((n, 0, line, 'ENUM_MULTI'))
            enum[3] = True
            if empty_forms(line.strip()[1:]):
                found.append((n, 0, line, 'ENUM_EMPTY_FORM'))
            enum[2] += split_top(line.strip()[1:], '|')
            in_enum = True
        elif enum and not line.strip():
            pass  # пустая строка и строка-комментарий `//` между формами допустимы (AL-99)
        elif enum and not DECL_START.match(line) and not re.match(r"^\s*\w+\s*\{", line):
            found.append((n, 0, line, 'ENUM_MULTI'))  # строка без `|` между формами
        else:
            close_enum()
            enum = None
        if in_enum:
            i = 0
            while i < len(line):
                if line[i] == '"':
                    before = line[:i].rstrip()
                    if before and WORD_CH.match(before[-1]):
                        found.append((n, i, line, 'ENUM_VALUE'))
                    i = string_end(line, i)
                    continue
                i += 1
    for first, seg in code_segments(text):
        block = first > 0 and lines[first - 1].startswith('```')  # блок кода целиком; иначе ячейка, строка-ключ, элемент «При входе»
        found += [(first, pos, seg, label) for pos, label in branch_sep_errors(seg)]
        plain = '\n'.join('' if INCLUDE_ANY.match(l) else l for l in seg.split('\n'))
        found += [(first, pos, seg, label) for pos, label in number_errors(plain)]
        if not block and comment_at(seg) >= 0:
            found.append((first, comment_at(seg), seg, 'COMMENT'))
        outside = set(outside_strings(seg))
        if lang == 'en':
            found += [(first, m.start(), seg, 'FOR_EACH') for m in FOR_EACH.finditer(seg) if m.start() in outside]
            found += [(first, m.start(), seg, 'IN_EN') for m in IN_WORD_EN.finditer(seg) if m.start() in outside]
        else:
            found += [(first, m.start(), seg, 'LOOP_RU') for m in OLD_LOOP_RU.finditer(seg) if m.start() in outside]
            found += [(first, m.start(), seg, 'IN_RU') for m in IN_WORD_RU.finditer(seg) if m.start() in outside]
            found += [(first, m.start(), seg, 'CALL_RU:' + m.group(1)) for m in OLD_CALL_RU.finditer(seg) if m.start() in outside]
    for first, cell in event_cells(text):  # знак принадлежности в ячейке события: русское `в`, английское `in` (AL-100)
        outside = set(outside_strings(cell))
        rx, label = (IN_WORD_RU, 'IN_RU') if lang == 'ru' else (IN_WORD_EN, 'IN_EN')
        found += [(first, m.start(), cell, label) for m in rx.finditer(cell) if m.start() in outside]
    in_code = False
    for first, cell in event_cells(text):  # `//` в ячейке события вне литерала — ошибка; столбцы прозы — текст (AL-90)
        if comment_at(cell) >= 0:
            found.append((first, comment_at(cell), cell, 'COMMENT'))
    lit = [(f, s, False) for f, s in code_segments(text) if not lines[f].startswith('|')]
    lit += [(n, l, True) for n, l in enumerate(lines) if l.startswith('|') and not re.match(r'^\|[-:| ]+\|\s*$', l)]
    for first, seg, table in lit:
        i = 0
        while i < len(seg):
            if seg[i] == '"':
                esc = []
                i = string_end(seg, i, None, esc, table)
                found += [(first, p, seg, 'ESC') for p in esc]
                continue
            i += 1
    errs = []
    for first, pos, seg, label in found:
        if label.startswith('CALL_RU:'):
            w = label.split(':')[1]
            msg = V222_MSG['CALL_RU'] % (NEW_TYPE_WORD[w], w)
        else:
            msg = V222_MSG[label]
        e = '%s:%d: %s' % (name, first + seg.count('\n', 0, pos) + 1, msg)
        if e not in errs:
            errs.append(e)
    for n, w in old_type_words(text, lang):
        e = '%s:%d: %s' % (name, n, V222_MSG['TYPE'] % (w, NEW_TYPE_WORD[w]))
        if e not in errs:
            errs.append(e)
    return errs


HEADER_228 = {'machine': ('machine', 'revision', 'alula_version', 'language'), 'library': ('library', 'alula_version', 'language')}
def check_v228(text, name):
    """Формы 0.28 (AL-144, AL-146, AL-148…AL-152): шапка машины `machine`, `revision`, `alula_version`, `language`
    (ревизия — целое, по умолчанию 1), библиотеки `library`, `alula_version`, `language` (ревизии нет); `alula_version`
    — 0.28; сторона `machine <имя>` без скобок; записи 0.27 (фраза вратаря, `, запуск заново`, `то же`, второй ключ
    после `;`, `- Имя:`, `Начальное состояние:` без маркера, `полный словарь`) — ошибки."""
    errs, keys = [], []
    for n, line in enumerate(text.split('\n'), 1):
        if line.startswith('## '):
            break
        m = re.match(r'^- ([a-z_]+):\s*(.*?)\s*$', line)
        if m:
            keys.append((n, m.group(1), m.group(2)))
    kind = 'library' if any(k == 'library' for _, k, _ in keys) else 'machine'
    order = HEADER_228[kind]
    got = [(n, k, v) for n, k, v in keys if k in order]
    for n, k, v in got:
        if k == 'revision' and not re.match(r'^[1-9][0-9]*$', v):
            errs.append('%s:%d: ревизия `%s` — ревизия целое число (с 0.27, AL-144)' % (name, n, v))
        if k == 'alula_version' and v != '0.35':
            errs.append('%s:%d: `alula_version: %s` — образец пакета пишется на Алуле 0.35' % (name, n, v))
    for (_, k1, _), (n2, k2, _) in zip(got, got[1:]):
        if order.index(k2) <= order.index(k1):
            errs.append('%s:%d: шапка не по порядку: `%s` после `%s` (порядок 0.35: %s)' % (name, n2, k2, k1, ', '.join(order)))
    if kind == 'library':
        errs += ['%s:%d: у библиотеки нет ревизии (с 0.27 — `library`, `alula_version`, `language`, AL-144)' % (name, n) for n, k, _ in keys if k == 'revision']
    if not any(k == 'alula_version' for _, k, _ in keys):
        errs.append('%s:1: в шапке нет `alula_version` (с 0.27 — вместо `format`, AL-144)' % name)
    for n, line in enumerate(text.split('\n'), 1):
        if line.startswith('|') and re.search(r'\|\s*machine [^\s|;(]+\(', line):
            errs.append('%s:%d: сторона `machine` со скобками: с 0.27 типы берутся от вызываемой (`machine <имя>`, AL-146)' % (name, n))
        if line.startswith('|'):
            if 'human или agent по настройке' in line or 'human or agent by setting' in line:
                errs.append('%s:%d: фраза вратаря 0.27: с 0.28 — вид `gatekeeper`, настройка — столбец `настройка` (AL-148)' % (name, n))
            if re.search(r',\s*(запуск заново|rerun)\s*\|', line):
                errs.append('%s:%d: `, запуск заново` в «Куда»: с 0.28 режим — столбец `заново` (AL-150)' % (name, n))
            if re.search(r'\|\s*то же\s*\|', line):
                errs.append('%s:%d: назначение `то же`: с 0.28 — `то_же` (AL-152)' % (name, n))
        if 'полный словарь' in line or 'full map' in line:
            errs.append('%s:%d: тип из двух слов: с 0.28 — `полный_словарь`/`full_map` (AL-152)' % (name, n))
        if re.match(r'^- .*; *(набор|проверка|set|check): ', line):
            errs.append('%s:%d: второй ключ после `;`: с 0.28 ключи по одному в элементе (AL-149)' % (name, n))
        if re.match(r'^- (Имя|Name): ', line):
            errs.append('%s:%d: ключ `- Имя:` подключения: с 0.28 — `- Экземпляр:` (AL-152)' % (name, n))
        if re.match(r'^(Начальное состояние|Initial state): ', line):
            errs.append('%s:%d: `Начальное состояние:` без маркера: с 0.28 — элемент списка (AL-152)' % (name, n))
    return errs


def check_removed(text, name):
    """Убранное событие `слово(…)`/`word(…)` (AL-38) в строках таблиц."""
    return ['%s:%d: событие `слово(…)` убрано, пишется `сигнал(…)` (AL-38)' % (name, n)
            for n, line in enumerate(text.split('\n'), 1) if line.startswith('|') and re.search(r'\| (?:слово|word)\(', line)]
