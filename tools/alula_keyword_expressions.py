"""Разбор выражений, строк и блоков образцов, проверки до формата 2.19."""

import re


UNICODE_OPS = '≥≤≠→⇒∈‥'
DEF_HEAD = re.compile(r'^\s*(?:(?:внешняя|external)\s+)?(?:функция|fn|определение|define|definition)\s+[^\s(]+\s*\(')
EXTERNAL_HEAD = re.compile(r'^\s*(?:внешняя|external)\s+')  # объявление внешней функции без тела (AL-123)
EXTERNAL_226 = re.compile(r'^\s*(?:(?:внешняя|external)\s+(?:функция|fn)\s+)?([^\s(]+)\s*\(')  # с 2.26 — без слов `внешняя функция` (AL-142)
EXTERNAL_SECTIONS = ('Внешние функции', 'External functions', 'Инструменты', 'Tools')
EXTERNAL_CLASS = re.compile(r'\s*(?:изменчивая|действующая|volatile|acting)(?!\w)')  # необязательное слово класса после списка параметров (AL-123)  # начало заголовка функции (AL-83); прежнее слово — чтобы знаки заголовка читались верно, ошибку даёт `check_v221`
OLD_DEF_HEAD = re.compile(r'^\s*(?:определение|define|definition)\s+[^\s(]+\s*\(')  # прежнее слово объявления (до 2.21)
OLD_INCLUDE = re.compile(r'^\s*(?:определения|definitions):')  # прежняя строка подключения (до 2.21; с 2.21 — файл функций)
PARSE_ARROW = re.compile(r'(?:разбор|parse):\s*[\w.]+\s*(?:\([^()]*\))?\s*(->)')  # `разбор: примитив[("роль")] -> Тип`
ASSIGN_EQ = re.compile(r'(?<![=<>!])=(?!=)')  # знак `=` вне `==`, `<=`, `>=`, `!=`; `=>` — тело (AL-67)


class DefHeader:
    """Заголовок функции в блоке кода, в том числе перенесённый на несколько строк (AL-67, AL-84): пока скобка параметров
    не закрыта, считается глубина скобок по строкам; стрелка `->` сразу после закрывающей скобки — на той же строке или
    в начале следующей — тип результата; после неё первым идёт либо `{` (тело-блок, AL-84), либо знак `=` (не `==`, `<=`,
    `>=`, `!=`), и он обязан быть `=>`; первый знак тела после `=>` (на той же строке или в начале следующей непустой) —
    не `{`: `=> {` после заголовка — ошибка (AL-84)."""

    def __init__(self):
        self.empty_block = False
        self.functions = False
        self.ext_section = False  # строки блока кода раздела `## Внешние функции`: объявления без слов `внешняя функция` (2.26, AL-142)
        self.reset()

    def reset(self):
        # seek: None, 'arrow' (скобка закрыта, ждём `->`), 'eq' (ждём `{` или `=>`), 'body' (после `=>` ждём начало тела),
        # 'block' (после `{` тела-блока ждём его содержимое: `}` первым — пустое тело-блок, AL-84)
        self.depth, self.seek = 0, None
        self.external = False

    def line(self, line):
        """Возвращает (позиция стрелки типа результата в строке или None, тело записано через `=`, `=> {`); пустое
        тело-блок (`-> Тип {}`, `{` и `}` на соседних строках) отмечается в `self.empty_block`. Строковые литералы
        `"…"` заголовка (набор литералов в типе результата) не читаются: их знаки `=`, `{`, `(` в счёт не идут."""
        self.empty_block = False
        line = mask_strings(line)
        pos, arrow, old_body, arrow_block = 0, None, False, False
        if self.seek == 'block':
            rest = line.strip()
            if rest:
                self.empty_block = rest.startswith('}')
                self.reset()
            return None, False, False
        m = DEF_HEAD.match(line) or (EXTERNAL_226.match(line) if (self.functions or self.ext_section) and not self.depth and self.seek is None else None)
        if m:
            self.depth, self.seek, pos = 1, None, m.end()
            self.external = bool(EXTERNAL_HEAD.match(line)) or self.ext_section
        if self.depth:
            i = pos
            while i < len(line) and self.depth:
                self.depth += {'(': 1, ')': -1}.get(line[i], 0)
                i += 1
            if self.depth:
                return None, False, False
            self.seek, pos = 'arrow', i
        if self.seek == 'arrow':
            if getattr(self, 'external', False):
                c = EXTERNAL_CLASS.match(line[pos:])
                if c:
                    pos += c.end()
            r = re.match(r'\s*->', line[pos:])
            if r and getattr(self, 'external', False):
                arrow = pos + r.end() - 2  # тип результата внешней функции; тела нет
                self.reset()
                return arrow, False, False
            if getattr(self, 'external', False):
                self.reset()  # внешняя функция без результата и без тела
                return None, False, False
            if r:
                arrow, pos, self.seek = pos + r.end() - 2, pos + r.end(), 'eq'
            elif line[pos:].strip():
                self.reset()  # после параметров не `->`: не заголовок с типом результата
        if self.seek == 'eq':
            eq = ASSIGN_EQ.search(line, pos)
            brace = line.find('{', pos)
            if brace >= 0 and (eq is None or brace < eq.start()):
                rest = line[brace + 1:].strip()  # тело-блок `-> Тип {` (AL-84)
                if rest:
                    self.empty_block = rest.startswith('}')
                    self.reset()
                else:
                    self.seek = 'block'
            elif eq:
                old_body = line[eq.start() + 1:eq.start() + 2] != '>'
                if old_body:
                    self.reset()
                else:
                    self.seek, pos = 'body', eq.start() + 2
        if self.seek == 'body':
            rest = line[pos:].strip()
            if rest:
                arrow_block = rest.startswith('{')
                self.reset()
        return arrow, old_body, arrow_block


def mask_strings(line):
    """Строка, где содержимое строковых литералов `"…"` заменено знаком `_` (длина и позиции те же)."""
    out, i = list(line), 0
    while i < len(line):
        if line[i] == '"':
            e = string_end(line, i)
            for k in range(i + 1, max(i + 1, e - 1)):
                out[k] = '_'
            i = e
            continue
        i += 1
    return ''.join(out)


def comment_at(line):
    """Позиция `//` вне текстовых литералов или -1 (AL-90): в блоке кода и после заголовка `##`/`###` — начало комментария."""
    return mask_strings(line).find('//')


def strip_comment(line):
    """Строка блока кода без комментария `//` до конца строки (AL-90); `//` внутри литерала (`"http://x"`) — текст."""
    c = comment_at(line)
    return line if c < 0 else line[:c].rstrip()


def old_records(line, header=None):
    """Прежняя запись (до 2.18) в строке кода, таблицы или строке-ключе: (тело через `=`, лишние `->`).
    `->` допустим только как тип результата — после списка параметров функции (`header`, см. `DefHeader`)
    и в `разбор: … -> Тип`; любой другой `->` — ветка `выбор` или лямбда (AL-68, AL-69)."""
    allowed = {m.start(1) for m in PARSE_ARROW.finditer(line)}
    res, old_body, _ = (header or DefHeader()).line(line)
    if res is not None:
        allowed.add(res)
    arrows = [m.start() for m in re.finditer('->', line) if m.start() not in allowed]
    return old_body, arrows


CELL_PIPE = re.compile(r'(?<!\\)\|')
# столбцы таблиц, где стоит код (выражения и действия); прочие столбцы (имена, типы, «примечание»/`note`, «Куда»,
# «читает», «пишет», сигналы) — не код, проверка блоков их не читает
CODE_COLUMNS = {'значение', 'value', 'по умолчанию', 'default', 'начальное', 'initial', 'не убывает', 'non_decreasing',
                'профиль', 'profile', 'условие', 'condition', 'действия', 'actions', 'выражение', 'expression',
                'когда', 'when', 'ответ', 'response'}
# строки-ключи, значение которых — код; «При входе» без значения открывает вложенный список действий
CODE_KEYS = re.compile(r'^- (?:При входе|On entry|Инвариант|Invariant|Предел запросов|Request limit|Срок тишины|Idle term|'
                       r'Кроме|Except):\s*(.*)$')
ENTRY_KEY = re.compile(r'^- (?:При входе|On entry):\s*$')
WORD_CH = re.compile(r'\w')


def word_at(s, i, w):
    """Слово `w` в позиции i, не часть другого слова."""
    if not s.startswith(w, i):
        return False
    before = s[i - 1] if i else ' '
    after = s[i + len(w)] if i + len(w) < len(s) else ' '
    return not WORD_CH.match(before) and not WORD_CH.match(after)


ESCAPE = re.compile(r'\\(?:["\\$ntr0]|u\{([0-9A-Fa-f]{1,6})\})')  # закрытый список escape (AL-92, D467 §2 Новы)


def string_end(s, i, errs=None, esc=None, table=False):
    """Позиция после строкового литерала, который начинается кавычкой в позиции i: знак `\\` экранирует следующий знак,
    вставка `${ … }` (AL-80) читается до своей `}` с вложенными литералами; нет закрывающей кавычки — конец строки.
    В `errs` (список) кладутся (позиция, метка): `EMPTY_INS` — пустая вставка `${}`, `OPEN_INS` — незакрытая вставка.
    В `esc` (список) кладутся позиции escape вне закрытого списка (AL-92): `\\"`, `\\\\`, `\\$`, `\\n`, `\\t`, `\\r`, `\\0`,
    `\\u{HEX}` (1–6 знаков, не суррогат, не больше 10FFFF); в строке таблицы (`table`) `\\|` — экранирование ячейки."""
    j = i + 1
    while j < len(s):
        ch = s[j]
        if ch == '\\':
            if esc is not None:
                m = ESCAPE.match(s, j)
                cp = int(m.group(1), 16) if m and m.group(1) else None
                ok = m is not None and (cp is None or not (0xD800 <= cp <= 0xDFFF or cp > 0x10FFFF))
                if not ok and not (table and s.startswith('\\|', j)):
                    esc.append(j)
            j += 2
            continue
        if ch == '"':
            return j + 1
        if s.startswith('${', j):
            depth, k = 1, j + 2
            while k < len(s) and depth:
                if s[k] == '"':
                    k = string_end(s, k, errs, esc, table)
                    continue
                depth += {'{': 1, '}': -1}.get(s[k], 0)
                k += 1
            if depth:
                if errs is not None:
                    errs.append((j, 'OPEN_INS'))
                return len(s)
            if errs is not None and not s[j + 2:k - 1].strip():
                errs.append((j, 'EMPTY_INS'))
            j = k
            continue
        j += 1
    return len(s)


def scan_top(s, i, stop):
    """Первая позиция на глубине 0 начиная с i, где `stop(s, j)` истинно; -1 при выходе из группы или в конце.
    Строковые литералы пропускаются."""
    depth = 0
    while i < len(s):
        ch = s[i]
        if ch == '"':
            i = string_end(s, i)
            continue
        if ch in '([{':
            if depth == 0 and stop(s, i):
                return i
            depth += 1
        elif ch in ')]}':
            depth -= 1
            if depth < 0:
                return -1
        elif depth == 0 and stop(s, i):
            return i
        i += 1
    return -1


def outside_strings(s):
    """Позиции вне строковых литералов `"…"`."""
    out, i = [], 0
    while i < len(s):
        if s[i] == '"':
            i = string_end(s, i)
            continue
        out.append(i)
        i += 1
    return out


def block_close(s, j):
    """Позиция `}`, закрывающей `{` в позиции j (строки пропускаются)."""
    depth, x = 0, j
    while x < len(s):
        if s[x] == '"':
            x = string_end(s, x)
            continue
        depth += {'{': 1, '(': 1, '[': 1, '}': -1, ')': -1, ']': -1}.get(s[x], 0)
        if depth == 0:
            return x
        x += 1
    return len(s)


def branch_errors(seg, k):
    """Ветка с позиции k (после `то`/`иначе`): блок `{ … }`, не пустой. Возвращает (метка ошибки или None, конец)."""
    rest = seg[k:].lstrip()
    if not rest.startswith('{'):
        return 'AL-71', k
    j = k + len(seg[k:]) - len(rest)
    x = block_close(seg, j)
    if not seg[j + 1:x].strip():
        return 'EMPTY', x
    return None, x


def block_errors(seg):
    """Прежняя запись блоков (до 2.18) в участке кода: позиции и метки.
    (а) условное действие и выражение: после условия и `иначе`/`else` — непустой блок `{ … }` (AL-70, AL-71);
    страж ветки завершается знаком `=>`;
    (б) `для`/`for` (AL-94, AL-97): после выражения коллекции — блок `{ … }`, без двоеточия (AL-72);
    (в) `пусть`/`let` со словом `в`/`in` до конца привязки (AL-73, AL-75).
    Слова внутри строковых литералов не читаются."""
    out = []
    for i in outside_strings(seg):
        for w_if, w_then, w_else in (('если', 'то', 'иначе'), ('if', 'then', 'else')):
            if not word_at(seg, i, w_if):
                continue
            k = i + len(w_if)
            # A lambda belongs to its method. Skip that balanced block.
            while True:
                t = scan_top(seg, k, lambda s, j: word_at(s, j, w_then) or s[j] in '{;' or s.startswith('=>', j)
                             or s.startswith('\n\n', j))
                if t < 0 or seg[t] != '{' or not seg[t+1:].lstrip().startswith(('|', r'\|')):
                    break
                k = block_close(seg, t) + 1
                if k <= t:
                    break
            if t < 0 or seg.startswith('=>', t):
                continue
            if word_at(seg, t, w_then):
                out.append((i, 'OLD_THEN'))
                continue
            if seg[t] != '{':
                continue
            label, x = branch_errors(seg, t)
            if label:
                out.append((i, label))
                if label == 'AL-71':
                    continue
            tail = seg[x + 1:].lstrip()
            if word_at(tail, 0, w_else) and not tail[len(w_else):].lstrip().startswith('=>'):
                e0 = x + 1 + (len(seg[x + 1:]) - len(tail)) + len(w_else)
                label, _ = branch_errors(seg, e0)
                if label:
                    out.append((i, label))
        for w_for, w_in in (('для', 'из'), ('for', 'in')):
            if word_at(seg, i, w_for):
                c = scan_top(seg, i + len(w_for), lambda s, j: s[j] in ':{;|' or s.startswith('\n\n', j))
                if c < 0 or seg[c] != '{':
                    out.append((i, 'AL-72'))
        for w_let, w_in in (('пусть', 'в'), ('let', 'in')):
            if word_at(seg, i, w_let):
                # привязка кончается `;`, концом ячейки, концом группы или пустой строкой; слово `в`/`in` до конца —
                # прежние `пусть … в выр` и `пусть … в действия` (AL-73, AL-75)
                c = scan_top(seg, i + len(w_let),
                             lambda s, j: s[j] in ';|' or s.startswith('\n\n', j)
                             or (word_at(s, j, w_in) and not re.match(r'\s*\[', s[j + len(w_in):])))  # `в […]`/`in […]` — принадлежность (AL-100)
                if c >= 0 and word_at(seg, c, w_in):
                    out.append((i, 'AL-75'))
    return out


BLOCK_MSG = {'AL-71': 'ветки `если` пишутся блоками: `если условие { … } иначе { … }` (AL-70, AL-71)',
             'OLD_THEN': 'Уберите `то` или `then` перед блоком условия (0.35)',
             'EMPTY': 'ветка `если` не пустая: блок `{ }` без содержимого не пишется, ненужную ветку `иначе` опускают (AL-70)',
             'AL-72': 'тело цикла пишется блоком: `для x из xs { … }` (`for x in xs { … }`), без двоеточия (AL-72, AL-97)',
             'AL-75': 'у `пусть` нет слова `в` (кроме знака принадлежности `в […]`): привязка — `пусть имя = выр;` в блоке `{ …; выр }` или `{ …; действия }` (AL-73, AL-75, AL-100)'}


def check_operators(text, name):
    """Знаки операторов только ASCII в блоках кода, строках таблиц и строках-ключах (AL-42); прежняя запись тела
    функции, ветки `выбор` и лямбды (`=`, `->` до 2.18, AL-67…AL-69) и тип `да/нет` (AL-66) — ошибка."""
    errs, in_code, header = [], False, DefHeader()
    for n, line in enumerate(text.split('\n'), 1):
        if line.startswith('```'):
            in_code = not in_code
            header.reset()
            continue
        if not in_code and line.startswith('## '):
            header.functions = strip_comment(line[3:]).strip() in ('Функции', 'Functions')
            header.ext_section = strip_comment(line[3:]).strip() in EXTERNAL_SECTIONS
        if not (in_code or line.startswith('|') or line.lstrip().startswith('- ')):
            continue
        if in_code:
            line = strip_comment(line)  # комментарий `//` блока кода (AL-90) не читается
        if any(ch in line for ch in UNICODE_OPS):
            errs.append('%s:%d: знак оператора не ASCII (%s)' % (name, n, ''.join(ch for ch in UNICODE_OPS if ch in line)))
        old_body, arrows = old_records(line, header if in_code else None)
        if old_body:
            errs.append('%s:%d: тело функции из одного выражения пишется после `=>`, а не `=` (AL-67)' % (name, n))
        if arrows:
            errs.append('%s:%d: ветка `выбор` пишется через `=>`, лямбда через `|…|`, `->` — только перед типом результата (AL-68, AL-69)' % (name, n))
        if 'да/нет' in line:
            errs.append('%s:%d: тип `да/нет` с 2.18 пишется `булево` (AL-66)' % (name, n))
    errs += [e for e in segment_errors(text, name) if e not in errs]
    return errs


def code_segments(text):
    """Участки кода для проверки блоков: (номер первой строки с 0, текст). Блок кода — целиком (заголовки и ветки
    переносятся на несколько строк); в таблице — ячейки столбцов кода (`CODE_COLUMNS`) по заголовку таблицы;
    значение строки-ключа кода (`CODE_KEYS`) и элементы вложенного списка «При входе». Проза — столбцы
    «примечание»/`note`, имена, типы, абзацы и прочие строки списка — не читается."""
    lines = text.split('\n')
    segs, start, cols, prev_table, entry = [], None, [], False, False
    for n, line in enumerate(lines):
        if line.startswith('```'):
            if start is None:
                start = n + 1
            else:
                segs.append((start, '\n'.join(strip_comment(l) for l in lines[start:n])))  # без комментариев `//` (AL-90)
                start = None
            continue
        if start is not None:
            continue
        is_table = line.startswith('|')
        if is_table:
            cells = [c.strip() for c in CELL_PIPE.split(line.strip())[1:-1]]
            if not prev_table:
                cols = [i for i, c in enumerate(cells) if c.lower() in CODE_COLUMNS]
            elif not re.match(r'^\|[-:| ]+\|$', line):
                segs += [(n, cells[i]) for i in cols if i < len(cells)]
        prev_table = is_table
        m = CODE_KEYS.match(line)
        if m:
            segs.append((n, m.group(1)))
        if ENTRY_KEY.match(line):
            entry = True
        elif entry and re.match(r'^\s+- ', line):
            segs.append((n, line.strip()[2:]))
        elif line.strip():
            entry = False
    return segs


def segment_errors(text, name):
    """Проверка блоков `{ … }` (AL-70…AL-75) по участкам кода (`code_segments`)."""
    errs = []
    for first, seg in code_segments(text):
        for pos, label in block_errors(seg):
            e = '%s:%d: %s' % (name, first + seg.count('\n', 0, pos) + 1, BLOCK_MSG[label])
            if e not in errs:
                errs.append(e)
    return errs


# макросы каталога (раздел 12): с 2.19 — методы списка `xs.фильтр(…)`, вызов функцией — ошибка (AL-78)
MACROS = {'ru': ('фильтр', 'отобразить', 'любой', 'все', 'количество', 'первый_где', 'свёртка', 'словарь'),
          'en': ('filter', 'map', 'any', 'all', 'count', 'first_where', 'fold', 'dict')}
RANGE_WORD = {'ru': 'диапазон', 'en': 'range'}  # с 2.19 — оператор `a..b`, слова в файле нет (AL-76)
EVENT_COLUMNS = {'событие', 'event'}  # ячейка события: строки перехода, общие события, «При приёме»
OLD_RESPONSE = re.compile(r'(?:ответ|response):\s*[\w.]+\s*\(')  # прежний образец `ответ: Вар(…)` (AL-77)
OLD_SIGNAL = re.compile(r'(?:сигнал|signal)\(\s*[^(){}"]+?\(')  # прежний сигнал с полями `сигнал(с(…))` (AL-77)
# знак принадлежности: английское `in`, русское `в` (AL-100)
IN_BRACE = {'en': re.compile(r'(?<!\w)in\s*\{'), 'ru': re.compile(r'(?<!\w)(?:in|в)\s*\{')}  # прежнее множество `in {…}` (AL-79)
IN_LIST = {'en': re.compile(r'(?<!\w)in\s*\['), 'ru': re.compile(r'(?<!\w)(?:in|в)\s*\[')}
V219_MSG = {
    'RANGE': 'диапазон пишется `a..b`, вызова `диапазон(…)`/`range(…)` нет (AL-76)',
    'MACRO': 'функция списка каталога вызывается методом списка `xs.%s(…)`, а не функцией (AL-78)',
    'IN': 'множество после `%s` пишется литералом списка `%s […]`, а не `{…}` (AL-79, AL-100)',
    'EVENT': 'образец события с полями пишется в фигурных скобках: `ответ: Вар { поле }`, `сигнал(с { поле })` (AL-77)',
    'EMPTY_INS': 'пустая вставка `${}` в текстовом литерале (AL-80)',
    'OPEN_INS': 'незакрытая вставка `${…` в текстовом литерале (AL-80)',
    'SET_INS': 'литерал со вставкой `${…}` — текст, а не значение набора литералов `"a" | "b"` (AL-80)',
    'IN_INS': 'литерал со вставкой `${…}` не стоит в множестве `%s […]` (AL-80)',
}


def event_cells(text):
    """Ячейки событий: (номер строки с 0, текст) столбцов «Событие»/«событие» (`Event`/`event`) таблиц вне блоков кода."""
    out, in_code, cols, prev = [], False, [], False
    for n, line in enumerate(text.split('\n')):
        if line.startswith('```'):
            in_code = not in_code
            continue
        is_table = not in_code and line.startswith('|')
        if is_table:
            cells = [c.strip() for c in CELL_PIPE.split(line.strip())[1:-1]]
            if not prev:
                cols = [i for i, c in enumerate(cells) if c.lower() in EVENT_COLUMNS]
            elif not re.match(r'^\|[-:| ]+\|$', line):
                out += [(n, cells[i]) for i in cols if i < len(cells)]
        prev = is_table
    return out


LOOP_HEAD = re.compile(r'(?<!\w)for\s+(?:each\s+)?\w+\s*$')  # `for x` перед `in` (до 2.22 — `for each x`): слово цикла, а не множество (AL-79, AL-94)


def loop_in(seg, i):
    """Слово `in` в позиции i — слово цикла `for <имя> in` (английский файл; в русском у цикла слово `в`)."""
    return LOOP_HEAD.search(seg, 0, i) is not None


def literal_errors(seg, table, lang='en'):
    """Вставки в текстовых литералах участка (AL-80): пустая и незакрытая вставка; литерал со вставкой рядом со знаком
    набора литералов (`|`; в строке таблицы — `\\|`) и внутри `in […]`. Возвращает список (позиция, метка)."""
    errs, spans, i = [], [], 0
    while i < len(seg):
        if seg[i] == '"':
            e = string_end(seg, i, errs)
            if '${' in seg[i:e].replace('\\$', ''):
                spans.append((i, e))
            i = e
            continue
        i += 1
    for a, b in spans:
        after = seg[b:].lstrip()
        before = seg[:a].rstrip()
        if table:
            near = after.startswith('\\|') or before.endswith('\\|')
        else:
            near = after.startswith('|') or before.endswith('|')
        if near:
            errs.append((a, 'SET_INS'))
    for m in IN_LIST[lang].finditer(seg):
        if loop_in(seg, m.start()):
            continue
        x = block_close(seg, m.end() - 1)
        errs += [(a, 'IN_INS') for a, b in spans if m.end() <= a < x]
    return errs


def check_v219(text, name, lang):
    """Прежняя запись до 2.19 и вставки в литералах (AL-76…AL-80): вызов `диапазон(…)`, макрос каталога функцией и `in {`
    в участках кода (`code_segments`); `in {` и прежний образец в ячейке события; вставки — в участках кода и в строках таблиц."""
    found = []  # (номер строки с 0, позиция в участке, участок, метка, слово)
    macros = '|'.join(MACROS[lang])
    call = re.compile(r'(?<![\w.])(%s)\s*\(' % macros)
    rng = re.compile(r'(?<!\w)%s\s*\(' % RANGE_WORD[lang])
    segs = code_segments(text)
    for first, seg in segs:
        outside = set(outside_strings(seg))
        for m in rng.finditer(seg):
            if m.start() in outside:
                found.append((first, m.start(), seg, 'RANGE', ''))
        for m in call.finditer(seg):
            if m.start() in outside:
                found.append((first, m.start(), seg, 'MACRO', m.group(1)))
        for m in IN_BRACE[lang].finditer(seg):
            if m.start() in outside and not loop_in(seg, m.start()):
                found.append((first, m.start(), seg, 'IN', ''))
    for first, cell in event_cells(text):
        outside = set(outside_strings(cell))
        if any(m.start() in outside for m in IN_BRACE[lang].finditer(cell)):
            found.append((first, 0, cell, 'IN', ''))
        if OLD_RESPONSE.search(cell) or OLD_SIGNAL.search(cell):
            found.append((first, 0, cell, 'EVENT', ''))
    lines = text.split('\n')
    lit = [(f, s, False) for f, s in segs if not lines[f].startswith('|')]
    lit += [(n, l, True) for n, l in enumerate(lines) if l.startswith('|') and not re.match(r'^\|[-:| ]+\|\s*$', l)]
    for first, seg, table in lit:
        found += [(first, pos, seg, label, '') for pos, label in literal_errors(seg, table, lang)]
    errs = []
    for first, pos, seg, label, word in found:
        sign = 'в' if lang == 'ru' else 'in'  # знак принадлежности по языку файла (AL-100)
        msg = V219_MSG[label] % word if label == 'MACRO' else (V219_MSG[label] % ((sign,) * V219_MSG[label].count('%s')))
        e = '%s:%d: %s' % (name, first + seg.count('\n', 0, pos) + 1, msg)
        if e not in errs:
            errs.append(e)
    return errs


DEF_NAME = re.compile(r'^\s*(?:функция|fn)\s+([^\s(]+)\s*\(')


def split_top(s, sep=','):
    """Деление по разделителю вне скобок ()[]{}."""
    out, depth, cur = [], 0, ''
    for ch in s:
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    out.append(cur)
    return [x.strip() for x in out if x.strip()]
