"""Перенос Markdown машин и библиотек на формат 2.26 и «Паузу» 0.9.1."""

import hashlib
import os
import re


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LIBS = os.path.join(ROOT, 'libs')

# ---- слова 2.25 и 2.26 по языку файла -------------------------------------------------------------------------------------------------------------

W = {
    'ru': {
        'ends': 'Концы', 'output': 'Выход', 'obliges': 'Обязывает', 'requires': 'Требует', 'states': 'Состояния', 'data': 'Данные',
        'parties': 'Стороны', 'types': 'Типы', 'includes': 'Подключения', 'external': 'Внешние функции', 'common': 'Общие события',
        'parts': 'Части ответа', 'signals_sec': 'Сигналы', 'num': '№', 'event': 'Событие', 'cond': 'Условие', 'actions': 'Действия',
        'to': 'Куда', 'field': 'поле запроса', 'expr': 'выражение', 'reads_col': 'читает', 'executor': 'исполнитель', 'json_name': 'JSON-имя', 'signal_ev': 'сигнал', 'writes': 'пишет', 'name': 'имя',
        'counter': 'счётчик', 'signals': 'сигналы', 'parts_col': 'части', 'immediate': 'сразу', 'reads_key': 'Читает',
        'operation': 'операция', 'party_col': 'сторона', 'fields_col': 'поля', 'part_ev': 'часть', 'deadline': None, 'timeout': None,
        'keys': ['Сторона', 'Срок тишины', 'Правит', 'Возвратов формы', 'Запрос', 'При входе', 'При приёме', 'Кроме', 'Результат',
                 'Предел запросов', 'Инвариант'],
        'ext_prefix': 'внешняя функция ', 'functions_hdr': 'Функции', 'fragment_hdr': 'Фрагмент', 'library_hdr': 'Библиотека',
        'engine': ['запрос_вызова', 'открытые_запросы'], 'mechanics': 'механика', 'failcode': 'КодСбоя', 'type_kw': 'тип',
        'file': 'Файл', 'hash': 'Хеш', 'param': 'параметр', 'value': 'значение', 'pause': 'Пауза',
        'pause_params': {'сигнал_остановки': 'сигнал_остановки', 'код_остановки': 'код_остановки', 'вложенные': 'вложенные',
                         'отмена_запросов': 'отмена_запросов', 'вход_заново': 'вход_заново'},
        'pause_note': ('право_записи', 'право записи'), 'pause_file': 'libs/pause.alula.md', 'functions_kw': 'функции',
        'halt_code': 'код_остановки', 'stop': 'остановка', 'reason': 'причина', 'reason_type': 'ПричинаПаузы', 'halted': 'Остановлена',
        'cancelled': 'Отменена', 'on_entry': 'При входе', 'except': 'Кроме', 'if': 'если', 'then': 'то', 'in': 'в', 'name_key': 'Имя',
        'let': 'пусть', 'else': 'иначе',
        'halted_end': 'ОСТАНОВЛЕНО',
    },
    'en': {
        'ends': 'Ends', 'output': 'Output', 'obliges': None, 'requires': 'Requires', 'states': 'States', 'data': 'Data',
        'parties': 'Parties', 'types': 'Types', 'includes': 'Includes', 'external': 'External functions', 'common': 'Common events',
        'parts': 'Response parts', 'signals_sec': 'Signals', 'num': '№', 'event': 'Event', 'cond': 'Condition', 'actions': 'Actions',
        'to': 'To', 'field': 'request_field', 'expr': 'expression', 'reads_col': 'reads', 'executor': 'executor', 'json_name': 'json_name', 'signal_ev': 'signal', 'writes': 'writes', 'name': 'name',
        'counter': 'counter', 'signals': 'signals', 'parts_col': 'parts', 'immediate': 'immediate', 'reads_key': 'Reads',
        'operation': 'operation', 'party_col': 'party', 'fields_col': 'fields', 'part_ev': 'part', 'deadline': 'deadline',
        'timeout': 'timeout',
        'keys': ['Party', 'Idle term', 'Edits', 'Form returns', 'Request', 'On entry', 'On accept', 'Except', 'Result', 'Request limit',
                 'Invariant'],
        'ext_prefix': 'external fn ', 'functions_hdr': 'Functions', 'fragment_hdr': 'Fragment', 'library_hdr': 'Library',
        'engine': ['call_request_id', 'open_requests'], 'mechanics': 'mechanics', 'failcode': 'FailCode', 'type_kw': 'type',
        'file': 'File', 'hash': 'Hash', 'param': 'parameter', 'value': 'value', 'pause': 'Pause',
        'pause_params': {'halt_signal': 'halt_signal', 'halt_code': 'halt_code', 'nested': 'nested', 'cancel_requests': 'request_cancel',
                         'reenter': 'reentry'},
        'pause_note': ('write_right', 'write right'), 'pause_file': 'libs/pause.en.alula.md', 'functions_kw': 'functions',
        'halt_code': 'halt_code', 'stop': 'stop_reason', 'reason': 'reason', 'reason_type': 'PauseReason', 'halted': 'Halted',
        'cancelled': 'Cancelled', 'on_entry': 'On entry', 'except': 'Except', 'if': 'if', 'then': 'then', 'in': 'in', 'name_key': 'Name',
        'let': 'let', 'else': 'else',
        'halted_end': 'Halted',
    },
}
HEADER_KEYS = ['machine', 'machine_version', 'format', 'language', 'library', 'fragment', 'functions_version']
# коды библиотеки `контракт` (7а): JSON-значения перечисления КодСбоя
CONTRACT_CODES = {'no_result', 'model_refused', 'connection_lost', 'form_not_fixed', 'timeout', 'stopped_by_human', 'ceiling_reached',
                  'cancelled', 'max_tokens', 'max_turn_requests'}
# библиотеки функций 2.25, которые шли с переводчиком: имя подключения -> латинское имя файла в libs/ пакета
KNOWN_FUNCTIONS = {'арифметика_цикла': 'cycle_arithmetic', 'cycle_arithmetic': 'cycle_arithmetic'}
# слова параметров «Паузы» 2.25, которые в 2.26 — строки набора литералов
PAUSE_QUOTED = {'сигнал_остановки', 'отмена_запросов', 'вход_заново', 'halt_signal', 'cancel_requests', 'reenter'}


def lib_hash(text):
    """Хеш библиотеки (раздел 9): 12 знаков SHA-256 после нормализации (BOM, LF, пробелы в конце строк, один LF в конце)."""
    if text.startswith('\ufeff'):
        text = text[1:]
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    lines = [l.rstrip(' \t') for l in text.split('\n')]
    while lines and lines[-1] == '':
        lines.pop()
    return hashlib.sha256(('\n'.join(lines) + '\n').encode('utf-8')).hexdigest()[:12]


# ---- таблицы -----------------------------------------------------------------------------------------------------------------------------------

def split_row(line):
    """Ячейки строки таблицы `| a | b |`; `\\|` внутри ячейки — знак, а не граница."""
    s = line.strip()
    if s.startswith('|'):
        s = s[1:]
    if s.endswith('|') and not s.endswith('\\|'):
        s = s[:-1]
    cells, cur, i = [], '', 0
    while i < len(s):
        if s[i] == '\\' and i + 1 < len(s) and s[i + 1] == '|':
            cur += '\\|'
            i += 2
            continue
        if s[i] == '|':
            cells.append(cur.strip())
            cur = ''
        else:
            cur += s[i]
        i += 1
    cells.append(cur.strip())
    return cells


def join_row(cells):
    return '| ' + ' | '.join(cells) + ' |' if all(cells) else '|' + '|'.join((' %s ' % c) if c else '  ' for c in cells) + '|'


def is_sep(line):
    return re.match(r'^\s*\|(\s*:?-+:?\s*\|)+\s*$', line) is not None


def sep_row(n):
    return '|' + '---|' * n


def strip_comment(s):
    """Заголовок без комментария `//`."""
    i = s.find('//')
    return (s[:i] if i >= 0 else s).strip()


def dash(c):
    return c.strip() in ('—', '-')


# ---- файл машины, библиотеки функций -----------------------------------------------------------------------------------------------------------

def file_lang(lines):
    for l in lines[:40]:
        m = re.match(r'^\s*(?:-\s+)?language:\s*(\w+)', l)
        if m:
            return m.group(1)
    return 'ru'


def file_format(lines):
    for l in lines[:40]:
        m = re.match(r'^\s*(?:-\s+)?format:\s*([0-9.]+)', l)
        if m:
            return m.group(1)
    return None


def sections_of(lines):
    """Разделы `##`: [(начало, конец, ключ без комментария)]; до первого — шапка."""
    out, start, title = [], None, None
    fence = False
    for i, l in enumerate(lines):
        if l.strip().startswith('```'):
            fence = not fence
        if not fence and l.startswith('## '):
            if start is not None:
                out.append((start, i, title))
            start, title = i, strip_comment(l[3:])
    if start is not None:
        out.append((start, len(lines), title))
    return out


def tables_in(lines, a, b):
    """Таблицы между строками a и b: [(начало, конец)], начало — строка заголовка."""
    out, i = [], a
    while i < b:
        if lines[i].lstrip().startswith('|') and i + 1 < b and is_sep(lines[i + 1]):
            j = i + 2
            while j < b and lines[j].lstrip().startswith('|'):
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def party_signals(cell):
    """Имена сигналов ячейки `сигналы`: `a { поле тип }, b` -> {a, b}."""
    return {re.split(r'[\s{(]', x.strip(), maxsplit=1)[0] for x in split_top(cell) if x.strip() and not dash(x)}


def collect_parties(lines, w, psignals=None):
    """Счётчики сторон (имена из столбца `счётчик`); в psignals — сигналы каждой стороны."""
    counters = set()
    for a, b, title in sections_of(lines):
        if title != w['parties']:
            continue
        for ta, tb in tables_in(lines, a, b):
            head = split_row(lines[ta])
            if w['counter'] not in head:
                continue
            k = head.index(w['counter'])
            sk = head.index(w['signals']) if w['signals'] in head else None
            for r in range(ta + 2, tb):
                cells = split_row(lines[r])
                if k < len(cells) and not dash(cells[k]):
                    counters.add(cells[k])
                if psignals is not None and sk is not None and sk < len(cells):
                    psignals[cells[0]] = party_signals(cells[sk])
    return counters


def unused_mechanics(lines, w, counters):
    """Данные «пишет механика», которые не счётчики и не данные движка и которых файл больше нигде не называет (кроме `## Имена`)."""
    out = set()
    for a, b, title in sections_of(lines):
        if title != w['data']:
            continue
        for ta, tb in tables_in(lines, a, b):
            head = split_row(lines[ta])
            if w['writes'] not in head:
                continue
            wc, nc = head.index(w['writes']), head.index(w['name'])
            for r in range(ta + 2, tb):
                cells = split_row(lines[r])
                if wc >= len(cells) or cells[wc] != w['mechanics'] or cells[nc] in counters or cells[nc] in w['engine']:
                    continue
                name = cells[nc]
                pat = re.compile(r'(?<![\w])%s(?![\w])' % re.escape(name))
                names_row = re.compile(r'^\|\s*%s\s*\|\s*[A-Za-z_][A-Za-z0-9_]*\s*\|\s*$' % re.escape(name))
                uses = [i for i, l in enumerate(lines) if i != r and pat.search(l) and not names_row.match(l)]
                if not uses:
                    out.add(name)
    return out


def balanced_call(lines, i, name):
    """Вызов `Имя(…)` с начала строки i, возможно на нескольких строках: (текст аргументов, номер последней строки)."""
    text = lines[i].strip()[len(name):].lstrip()
    j = i
    depth = 0
    buf = ''
    while True:
        for ch in text:
            buf += ch
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
        if depth <= 0 or j + 1 >= len(lines):
            break
        j += 1
        text = ' ' + lines[j].strip()
    inner = buf.strip()
    if inner.startswith('(') and inner.endswith(')'):
        inner = inner[1:-1]
    return inner, j


def split_top(s, sep=','):
    out, depth, cur, q = [], 0, '', False
    for ch in s:
        if ch == '"':
            q = not q
        if not q:
            if ch in '([{':
                depth += 1
            elif ch in ')]}':
                depth -= 1
            elif ch == sep and depth == 0:
                out.append(cur.strip())
                cur = ''
                continue
        cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def quote(v):
    v = v.strip()
    return v if v.startswith('"') else '"%s"' % v


def lib_beside(machine_path, rel, src_name, run, line):
    """Файл библиотеки рядом с машиной: если его нет, кладётся копия из libs/ пакета. Хеш — по файлу рядом с машиной."""
    dest = os.path.normpath(os.path.join(os.path.dirname(machine_path), rel))
    if not os.path.exists(dest):
        src = os.path.join(LIBS, src_name)
        if not os.path.exists(src):
            run.place(machine_path, line, 'подключение', 'нет файла библиотеки %s в libs/ пакета: положите файл `%s` и впишите его хеш' % (src_name, rel))
            return None
        if not run.dry:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(src, encoding='utf-8') as f:
                text = f.read()
            with open(dest, 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)
        run.changed.append(dest)
        with open(src, encoding='utf-8') as f:
            return lib_hash(f.read())
    with open(dest, encoding='utf-8') as f:
        return lib_hash(f.read())


def includes_block(path, lines, a, b, w, lang, run):
    """Новое тело `## Подключения`: подзаголовки библиотек."""
    out = []
    i = a + 1
    while i < b:
        s = lines[i].strip()
        if s == '' or s.startswith('```') or s.startswith('//'):
            i += 1
            continue
        m = re.match(r'^%s:\s*(\S+)\s+\S+\s+\d+\s+\S+\s+([0-9a-f]{12})\s*$' % w['functions_kw'], s)
        if m:
            name = m.group(1)
            latin = KNOWN_FUNCTIONS.get(name)
            if latin is None:
                run.place(path, i + 1, 'подключение', 'библиотека функций `%s` не из пакета: перепишите файл функций библиотекой (раздел 9) и подключите подзаголовком `### %s`' % (name, name))
                i += 1
                continue
            src = latin + ('.en' if lang == 'en' else '') + '.alula.md'
            rel = 'libs/' + src
            h = lib_beside(path, rel, src, run, i + 1)
            out += ['', '### %s' % name, '- %s: %s' % (w['file'], rel), '- %s: %s' % (w['hash'], h or '<хеш>')]
            i += 1
            continue
        if s.startswith(w['pause'] + '('):
            inner, j = balanced_call(lines, i, w['pause'])
            rows, notes = [], []
            for arg in split_top(inner):
                if ':' not in arg:
                    run.place(path, i + 1, 'подключение', 'аргумент `%s` «Паузы» без имени: назовите параметр' % arg)
                    continue
                k, v = arg.split(':', 1)
                k, v = k.strip(), v.strip()
                if k == w['pause_note'][0]:
                    notes.append('// %s: %s' % (w['pause_note'][1], v.strip('"')))
                    continue
                if k not in w['pause_params']:
                    run.place(path, i + 1, 'подключение', 'параметр `%s` «Паузы» неизвестен: сверьте с libs/pause.alula.md' % k)
                    continue
                if k == w['halt_code']:
                    # 0.9.1: «Пауза» has no parameter of the code; the upgrade of the output keeps its value (pause_upgrade)
                    rows.append((w['halt_code'], quote(v)))
                    continue
                if k in PAUSE_QUOTED:
                    v = quote(v)
                elif v.startswith('['):
                    items = [x.strip() for x in v[1:-1].split(',') if x.strip()]
                    v = '[' + ', '.join(quote(x) for x in items) + ']'
                rows.append((w['pause_params'][k], v))
            h = lib_beside(path, w['pause_file'], os.path.basename(w['pause_file']), run, i + 1)
            out += ['', '### %s' % w['pause'], '- %s: %s' % (w['file'], w['pause_file']), '- %s: %s' % (w['hash'], h or '<хеш>'), '',
                    '| %s | %s |' % (w['param'], w['value']), sep_row(2)]
            out += [join_row([k, v]) for k, v in rows]
            out += notes
            i = j + 1
            continue
        run.place(path, i + 1, 'подключение', 'в `## %s` 2.26 — только подзаголовки библиотек: перенесите строку `%s` в прозу раздела машины' % (w['includes'], s[:60]))
        i += 1
    return out


def remove_failcode(path, lines, a, b, w, run):
    """Убрать объявление `тип КодСбоя перечисление …` с кодами контракта из блока `## Типы`; номера убираемых строк."""
    drop = set()
    i = a
    while i < b:
        if re.match(r'^\s*%s\s+%s\b' % (w['type_kw'], w['failcode']), lines[i]):
            j = i + 1
            while j < b and re.match(r'^\s*\|', lines[j]):
                j += 1
            codes = set(re.findall(r'"([a-z_0-9]+)"', ' '.join(lines[i:j])))
            if codes and codes <= CONTRACT_CODES:
                drop.update(range(i, j))
                while j < b and lines[j].strip() == '' and (j + 1 >= b or not lines[j + 1].strip().startswith('```')):
                    drop.add(j)
                    j += 1
            else:
                run.place(path, i + 1, 'тип', '`%s` объявлен машиной с кодами вне контракта (%s): тип даёт библиотека `контракт`, свои коды — своей библиотекой (7а)' % (w['failcode'], ', '.join(sorted(codes - CONTRACT_CODES))))
            i = j
        else:
            i += 1
    return drop


def migrate_md(path, text, run):
    lines = text.replace('\r\n', '\n').split('\n')
    fmt = file_format(lines)
    if fmt == '2.26':
        return pause_upgrade(path, text, run)
    if fmt != '2.25':
        run.place(path, 1, 'формат', 'формат %s: скрипт переносит только 2.25 -> 2.26' % fmt)
        return None
    lang = file_lang(lines)
    w = W[lang]
    title = lines[0] if lines else ''
    if title.startswith('# %s:' % w['fragment_hdr']):
        run.place(path, 1, 'фрагмент', 'фрагмент 2.25 — библиотека 2.26 (раздел 9): параметры обычных типов, `## Требует`, без `<…>`; образец — libs/pause.alula.md пакета')
        return None
    psignals = {}
    counters = collect_parties(lines, w, psignals)
    secs = sections_of(lines)
    ctx = {'party': None, 'state': None, 'dropped': unused_mechanics(lines, w, counters), 'msignals': set(), 'psignals': psignals}
    for a, b, t in secs:
        if t == w['signals_sec']:
            for ta, tb in tables_in(lines, a, b):
                for r in range(ta + 2, tb):
                    ctx['msignals'].add(split_row(lines[r])[0])
    # сигнал машины, которого нет ни у одной стороны, уходит вместе с `## Сигналы`: его строка `## Имена` тоже (место строки обращения называется отдельно)
    ctx['dropped'] |= {x for x in ctx['msignals'] if not any(x in sig for sig in psignals.values())}
    # части ответа (слой продукта 2.25): сторона -> имя части; объявления типов
    parts, part_types = {}, []
    for a, b, t in secs:
        if t == w['parts']:
            for ta, tb in tables_in(lines, a, b):
                head = split_row(lines[ta])
                for r in range(ta + 2, tb):
                    c = split_row(lines[r])
                    row = dict(zip(head, c))
                    party, name, fields = row.get(w['party_col'], ''), row.get(w['name'], ''), row.get(w['fields_col'], '')
                    parts[party] = name
                    part_types.append('%s %s { %s }' % (w['type_kw'], name, fields if not dash(fields) else ''))
    out = []
    drop = set()
    # шапка
    first_sec = secs[0][0] if secs else len(lines)
    is_functions = title.startswith('# %s:' % w['functions_hdr'])
    for i in range(first_sec):
        l = lines[i]
        m = re.match(r'^(\s*)(-\s+)?(%s):\s*(.*)$' % '|'.join(HEADER_KEYS), l)
        if i == 0 and is_functions:
            name = title.split(':', 1)[1].strip()
            out.append('# %s: %s' % (w['library_hdr'], name))
            continue
        if m:
            key, val = m.group(3), m.group(4)
            if key == 'format':
                val = '2.26'
            if key == 'functions_version':
                name = title.split(':', 1)[1].strip()
                latin = KNOWN_FUNCTIONS.get(name, name if re.match(r'^[a-z][a-z0-9_]*$', name) else None)
                if latin is None:
                    run.place(path, i + 1, 'библиотека', 'латинское имя библиотеки `%s`: впишите `- library: <имя>`' % name)
                    latin = name
                key, val = 'library', latin
            out.append('- %s: %s' % (key, val))
        else:
            out.append(l)
    kind = None
    has_types = any(t == w['types'] and [x for x in lines[a + 1:b] if x.strip() not in ('', '—', '-')] for a, b, t in secs)
    for a, b, t in secs:
        if part_types and not has_types:
            # раздела типов не было: он первый после шапки, тип части — в нём
            out += ['## ' + w['types'], '', '```'] + part_types + ['```', '']
            part_types = []
        body = [x.strip() for x in lines[a + 1:b] if x.strip()]
        if body == ['—'] or body == ['-']:
            continue
        if t in (w['parts'], w['signals_sec']):
            continue
        head_line = lines[a]
        if t == w['ends']:
            head_line = '## ' + w['output']
        elif w['obliges'] and t == w['obliges']:
            head_line = '## ' + w['requires']
        out.append(head_line)
        if t == w['includes']:
            out += includes_block(path, lines, a, b, w, lang, run)
            out.append('')
            continue
        tables = {ta: tb for ta, tb in tables_in(lines, a + 1, b)}
        sdrop = set()
        if t == w['types']:
            sdrop = remove_failcode(path, lines, a + 1, b, w, run)
        fence_close = None
        if t == w['types'] and part_types:
            for k in range(b - 1, a, -1):
                if lines[k].strip().startswith('```'):
                    fence_close = k
                    break
            if fence_close is None:
                run.place(path, a + 1, 'части', 'тип части объявите в блоке кода `## %s`: %s' % (w['types'], '; '.join(part_types)))
        i = a + 1
        while i < b:
            l = lines[i]
            if i in sdrop:
                i += 1
                continue
            if i == fence_close:
                out += part_types
                part_types = []
            if l.startswith('### '):
                m = re.match(r'^###\s+(.+?)\s+—\s+(\S+)', l)
                kind = m.group(2) if m else None
                ctx['state'], ctx['party'] = (m.group(1) if m else None), None
            pm = re.match(r'^\s*(?:-\s+)?%s:\s*([^;]+)' % re.escape(w['keys'][0]), l)
            if pm and t == w['states']:
                ctx['party'] = pm.group(1).strip()
            if i in tables:
                tb = tables[i]
                rows = table(path, lines, i, tb, t, kind, w, counters, parts, run, ctx)
                if not rows:
                    # «Запрос» только из строк, которые читал движок (2.25 `читает: исполнитель`): стороне ничего не уходит, строки `Запрос` нет
                    while out and out[-1].strip() == '':
                        out.pop()
                    if out and re.match(r'^-\s+%s:\s*$' % re.escape(w['keys'][4]), out[-1]):
                        out.pop()
                    if tb < b and lines[tb].strip() == '':
                        tb += 1
                out += rows
                i = tb
                continue
            s = l.strip()
            # строки-ключи
            km = re.match(r'^(\s*)(-\s+)?(%s):(.*)$' % re.escape(w['reads_key']), l)
            if km and t in (w['states'], w['common'], w['ends'], w['output']):
                i += 1
                continue
            km = re.match(r'^(\s*)(-\s+)?(%s):(.*)$' % '|'.join(re.escape(k) for k in w['keys']), l)
            if km and not km.group(1) and t in (w['states'], w['ends'], w['parties'], w['output'], w['data']):
                out.append('- %s:%s' % (km.group(3), km.group(4)))
                i += 1
                continue
            if t == w['external'] and s.startswith(w['ext_prefix']):
                out.append(l.replace(w['ext_prefix'], '', 1))
                i += 1
                continue
            out.append(l)
            i += 1
    text2 = '\n'.join(out)
    if part_types:
        run.place(path, 1, 'части', 'нет раздела `## %s`: объявите тип части: %s' % (w['types'], '; '.join(part_types)))
    up = pause_upgrade(path, text2, run)
    return text2 if up is None else up


# ---- «Пауза» 0.9.1: библиотека не пишет в данные машины ---------------------------------------------------------------------------------------

PAUSE_OLD_MARKS = ('код_остановки', 'halt_code')


def pause_upgrade(path, text, run):
    """Подключение «Паузы» с параметром `код_остановки` (пакет 0.9.0, вызов 2.25) — на «Паузу» 0.9.1: у библиотеки своё перечисление
    `ПричинаПаузы` и своё данное `причина`, машина читает `Пауза.причина` (раздел 9). Строка `код_остановки` таблицы значений убирается, файл
    библиотеки рядом — файл пакета (хеш заново); строки «Выхода» `остановка == "<код>"` и `остановка == "cancel_request"` ветвятся по
    `Пауза.причина`, ответ — с прежним текстом кода. Если конец ОСТАНОВЛЕНО читает `остановка` в «При входе», машина первым пунктом «При входе»
    пишет в своё данное прежний код (`если Пауза.причина == ПричинаПаузы.Остановлена то { остановка = "<код>" }`), а коды «Паузы» снимаются строкой
    `Кроме` — поведение и журнал прежние; иначе коды «Паузы» уходят из набора `остановка`. None — менять нечего."""
    lines = text.replace('\r\n', '\n').split('\n')
    lang = file_lang(lines)
    w = W[lang]
    secs = sections_of(lines)
    inc = [(a, b) for a, b, t in secs if t == w['includes']]
    if not inc:
        return None
    a, b = inc[0]
    head = None
    for i in range(a + 1, b):
        if lines[i].strip() == '### %s' % w['pause']:
            head = i
    if head is None:
        return None
    end = head + 1
    while end < b and not lines[end].startswith('### '):
        end += 1
    code, code_at, inst, file_at, hash_at = None, None, w['pause'], None, None
    for i in range(head + 1, end):
        c = split_row(lines[i]) if lines[i].strip().startswith('|') else []
        if len(c) == 2 and c[0] == w['halt_code']:
            code, code_at = c[1].strip().strip('"'), i
        m = re.match(r'^- (%s|%s):\s*(\S+)' % (w['file'], w['hash']), lines[i])
        if m and m.group(1) == w['file']:
            file_at = (i, m.group(2))
        elif m:
            hash_at = i
        m = re.match(r'^- %s:\s*(\S+)' % w['name_key'], lines[i])
        if m:
            inst = m.group(1)
    if code is None:
        return None
    del lines[code_at]
    if hash_at is not None and hash_at > code_at:
        hash_at -= 1
    # the file of the library beside the machine: the file of the package when it is the former one
    if file_at:
        dest = os.path.normpath(os.path.join(os.path.dirname(path), file_at[1]))
        src = os.path.join(LIBS, os.path.basename(w['pause_file']))
        old = None
        if os.path.exists(dest):
            with open(dest, encoding='utf-8') as f:
                old = f.read()
        if old is None or any(mk in old for mk in PAUSE_OLD_MARKS):
            with open(src, encoding='utf-8') as f:
                old = f.read()
            if not run.dry:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(old)
            if dest not in run.changed:
                run.changed.append(dest)
        if hash_at is not None:
            lines[hash_at] = '- %s: %s' % (w['hash'], lib_hash(old))
    stop = w['stop']
    reason = '%s.%s' % (inst, w['reason'])
    halted = '%s.%s' % (w['reason_type'], w['halted'])
    cancelled = '%s.%s' % (w['reason_type'], w['cancelled'])
    codes = {code: halted, 'cancel_request': cancelled}
    word = re.compile(r'(?<![\w.])%s(?![\w])' % re.escape(stop))
    secs = sections_of(lines)
    # the output: the rows of the codes of «Пауза» branch on its reason
    for sa, sb, t in secs:
        if t != w['output']:
            continue
        for ta, tb in tables_in(lines, sa, sb):
            for r in range(ta + 2, tb):
                c = split_row(lines[r])
                if len(c) != 3:
                    continue
                m = re.match(r'^%s\s*==\s*"([^"]*)"$' % re.escape(stop), c[1].strip())
                if m and m.group(1) in codes:
                    c[1] = '%s == %s' % (reason, codes[m.group(1)])
                    c[2] = word.sub('"%s"' % m.group(1), c[2])
                    lines[r] = join_row(c)
                    continue
                # `остановка в [..., "<код>"]`: the codes of «Пауза» leave the list, each gets its own row by the reason
                m = re.match(r'^%s\s+%s\s+\[(.*)\]$' % (re.escape(stop), re.escape(w['in'])), c[1].strip())
                if m:
                    items = [x.strip() for x in m.group(1).split(',') if x.strip()]
                    mine = [x for x in items if x.strip('"') in codes]
                    if mine:
                        rest = [x for x in items if x not in mine]
                        added = [join_row([c[0], '%s == %s' % (reason, codes[x.strip('"')]), word.sub(x, c[2])]) for x in mine]
                        if not rest:
                            lines[r] = '\n'.join(added)
                        else:
                            cond = '%s == %s' % (stop, rest[0]) if len(rest) == 1 else '%s %s [%s]' % (stop, w['in'], ', '.join(rest))
                            lines[r] = '\n'.join([join_row([c[0], cond, c[2]])] + added)
    lines = '\n'.join(lines).split('\n')
    # the end Halted: does it read the datum in On entry?
    end_head = None
    for i, l in enumerate(lines):
        if re.match(r'^### %s\s+—\s+' % re.escape(w['halted_end']), l):
            end_head = i
    reads = False
    if end_head is not None:
        j = end_head + 1
        while j < len(lines) and not lines[j].startswith('#'):
            if not lines[j].lstrip('- ').startswith(w['except'] + ':') and word.search(lines[j]):
                reads = True
            j += 1
    if reads:
        # «При входе» changes no data (rule 29): the end reads the former code by a binding `пусть`, the reads of the datum in its entry read the binding
        let_name = 'остановка_с_паузой' if lang == 'ru' else 'stop_with_pause'
        let_cancel = 'остановка_или_отмена' if lang == 'ru' else 'stop_or_cancel'
        # two bindings: an `если` does not nest in a branch of another one (format 3.3)
        let_items = ['%s %s = %s %s == %s %s { "cancel_request" } %s { %s }' % (w['let'], let_cancel, w['if'], reason, cancelled, w['then'], w['else'], stop),
                     '%s %s = %s %s == %s %s { "%s" } %s { %s }' % (w['let'], let_name, w['if'], reason, halted, w['then'], code, w['else'], let_cancel)]
        k = end_head + 1
        entry_at = None
        while k < len(lines) and not lines[k].startswith('#'):
            if re.match(r'^- %s:' % re.escape(w['on_entry']), lines[k]):
                entry_at = k
            k += 1
        if entry_at is not None:
            rest = lines[entry_at].split(':', 1)[1].strip()
            if rest:
                lines[entry_at:entry_at + 1] = ['- %s:' % w['on_entry'], '  - %s' % rest]
            k = entry_at + 1
            while k < len(lines) and lines[k].startswith('  '):
                lines[k] = word.sub(let_name, lines[k])
                k += 1
            lines[entry_at + 1:entry_at + 1] = ['  - %s;' % x for x in let_items]
        # the codes of «Пауза» are taken off the chain of the datum by the line Except
        k = end_head + 1
        done = False
        while k < len(lines) and not lines[k].startswith('#'):
            m = re.match(r'^(- %s:\s*%s\s+%s\s+\[)(.*)\]\s*$' % (re.escape(w['except']), re.escape(stop), re.escape(w['in'])), lines[k])
            if m:
                vals = [x.strip() for x in m.group(2).split(',') if x.strip()]
                for v in ['"%s"' % code, '"cancel_request"']:
                    if v not in vals:
                        vals.append(v)
                lines[k] = '%s%s]' % (m.group(1), ', '.join(vals))
                done = True
            k += 1
        if not done:
            run.place(path, end_head + 1, 'Пауза', 'у конца %s нет строки `- %s: %s %s […]`: добавьте коды "%s" и "cancel_request"' % (w['halted_end'], w['except'], stop, w['in'], code))
    else:
        # the codes of «Пауза» leave the set of the datum when the machine itself does not write them
        drop_at = None
        for sa, sb, t in secs:
            if t != w['data']:
                continue
            for ta, tb in tables_in(lines, sa, sb):
                for r in range(ta + 2, tb):
                    c = split_row(lines[r])
                    if c and c[0] == stop and len(c) > 1:
                        vals = [x.strip() for x in c[1].replace('\\|', '|').split('|')]
                        keep = []
                        for v in vals:
                            lit = v.strip('"')
                            if lit in codes and not re.search(r'%s\s*=\s*"%s"' % (re.escape(stop), re.escape(lit)), text):
                                continue
                            keep.append(v)
                        if len(keep) >= 2:
                            c[1] = ' \\| '.join(keep)
                            lines[r] = join_row(c)
                        else:
                            drop_at = r
        if drop_at is not None:
            # a set of one value is no type: the datum that only «Пауза» wrote goes with its line Except when nothing else names it, else it is a text
            except_line = re.compile(r'^- %s:\s*%s\s' % (re.escape(w['except']), re.escape(stop)))
            others = [k for k, l in enumerate(lines) if k != drop_at and word.search(l) and not except_line.match(l)]
            if others:
                c = split_row(lines[drop_at])
                c[1] = 'строка' if lang == 'ru' else 'str'
                lines[drop_at] = join_row(c)
            else:
                lines = [l for k, l in enumerate(lines) if k != drop_at and not except_line.match(l)]
    run.upgraded.add(os.path.normpath(path))
    run.pause_codes[os.path.normpath(path)] = code
    return '\n'.join(lines)


def table(path, lines, ta, tb, section, kind, w, counters, parts, run, ctx):
    head = split_row(lines[ta])
    rows = [split_row(lines[r]) for r in range(ta + 2, tb)]
    keep = list(range(len(head)))
    out_rows = []

    def drop_col(name):
        if name in head and head.index(name) in keep:
            keep.remove(head.index(name))

    def col(name):
        return head.index(name) if name in head else None

    if w['to'] in head:
        drop_col(w['num'])
        ev, cd, ac, to = col(w['event']), col(w['cond']), col(w['actions']), col(w['to'])
        operation = kind == w['operation'] and ev is not None
        if operation:
            if len(rows) != 1:
                run.place(path, ta + 1, 'операция', 'у операции %d строк: в 2.26 одна строка `Действия | Куда`' % len(rows))
            ok = all(r[ev] == w['immediate'] and dash(r[cd]) for r in rows) if cd is not None else all(r[ev] == w['immediate'] for r in rows)
            if ok:
                drop_col(w['event'])
                if cd is not None:
                    drop_col(w['cond'])
            else:
                run.place(path, ta + 1, 'операция', 'строка операции не `сразу` без условия: перепишите развилкой или операцией `Действия | Куда`')
        for r in rows:
            r = list(r) + [''] * (len(head) - len(r))
            for k in (cd, ac, to):
                if k is not None and dash(r[k]):
                    r[k] = ''
            if ev is not None:
                e = r[ev]
                sm = re.match(r'^%s\(\s*([^\s({)]+)' % re.escape(w['signal_ev']), e)
                if sm and sm.group(1) in ctx['msignals'] and section == w['states'] and ctx['party'] and sm.group(1) not in ctx['psignals'].get(ctx['party'], set()):
                    run.place(path, ta + 3 + len(out_rows), 'сигнал машины', 'сигнал `%s` из `## %s` в строке обращения %s к стороне `%s`: в 2.26 раздела `## %s` нет, сигнал машины — только сигнал протокола вызова (стоп, отмена запроса, сигналы от родителя) в общих событиях и ПАУЗЕ библиотеки (4.3, 9); строка не переносится механически — дайте сигнал стороне обращения или замените сигналом протокола (решение владельца машины)' % (sm.group(1), w['signals_sec'], ctx['state'], ctx['party'], w['signals_sec']))
                m = re.match(r'^%s\(\s*([^\s({]+)\s*(\{.*\})?\s*\)$' % re.escape(w['part_ev']), e)
                if m:
                    r[ev] = w['part_ev'] + (' ' + m.group(2) if m.group(2) else '')
                if w['deadline'] and e == w['deadline']:
                    r[ev] = w['timeout']
            out_rows.append(r)
    elif w['field'] in head:
        rc = col(w['reads_col'])
        drop_col(w['reads_col'])
        f, x = col(w['field']), col(w['expr'])
        for r in rows:
            r = list(r) + [''] * (len(head) - len(r))
            if rc is not None and r[rc] == w['executor']:
                continue
            if x is not None and (dash(r[x]) or r[x] == r[f]):
                r[x] = ''
            out_rows.append(r)
    elif section in (w['ends'], w['output']) and w['num'] in head:
        drop_col(w['num'])
        out_rows = [list(r) for r in rows]
    elif section == w['data'] and w['writes'] in head:
        wc, nc = col(w['writes']), col(w['name'])
        drop_col(w['writes'])
        for n, r in enumerate(rows):
            r = list(r) + [''] * (len(head) - len(r))
            name = r[nc]
            if name in counters or name in w['engine'] or name in ctx['dropped']:
                continue
            out_rows.append(r)
    elif w['json_name'] in head and ctx['dropped']:
        out_rows = [list(r) for r in rows if r[0] not in ctx['dropped']]
    elif section == w['parties'] and parts and w['signals'] in head and w['parts_col'] not in head:
        k = head.index(w['signals']) + 1
        head = head[:k] + [w['parts_col']] + head[k:]
        keep = list(range(len(head)))
        nc = col(w['name'])
        for r in rows:
            r = list(r)
            r = r[:k] + [parts.get(r[nc], '—')] + r[k:]
            out_rows.append(r)
    else:
        return lines[ta:tb]
    if not out_rows and w['field'] in head:
        return []
    res = [join_row([head[k] for k in keep]), sep_row(len(keep))]
    for r in out_rows:
        r = list(r) + [''] * (len(head) - len(r))
        res.append(join_row([r[k] for k in keep]))
    return res
