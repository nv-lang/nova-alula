#!/usr/bin/env python3
"""Проверка таблицы ключевых слов Алулы (`spec/alula-keywords.tsv`) и сверка с ней образцов машины.

Зачем: таблица слов — единый нормативный источник ключевых слов обоих языков Алулы (спецификация, раздел 1а);
образцы `spec/samples/agent-step.alula.md` (русский), `spec/samples/agent-step.en.alula.md` (английский) и запись
«Совещания» `spec/samples/meeting-definitions.alula.md` (русская) записаны на разных языках, и расхождение слов образца с таблицей
молчит до первой реализации разбора.
Что проверяет:
  1. таблица: первая строка — заголовок `kind<TAB>ru<TAB>en`; в каждой строке три колонки без пустых ячеек;
     `kind` — из закрытого перечня (header, section, column, kind_state, key, kind_party, event, destination, decl, type,
     expr, action, operator, readable, catalog, enum_value; вида `kind_param` с 2.26 нет — виды параметров заменены типами, AL-140),
     каждый вид представлен; в пределах вида слова `ru` не повторяются и слова `en` не повторяются (в разных видах слово может
     повторяться); слова 2.26 (AL-137…AL-143, `TABLE_226_ADDED`), 0.27 (AL-144, AL-145: `revision`, `alula_version`, `Требует данные`/`Requires data`,
     `Требует стороны`/`Requires parties`, `Требует концы`/`Requires ends`, `TABLE_227_ADDED`) и 0.28 (AL-148…AL-152: `настройка`/`setting`,
     `разбор`/`parse`, `заново`/`rerun`, `свободный_ввод`/`free_input`, `Набор`/`Set`, `Проверка`/`Check`, `Экземпляр`/`As`, `то_же`/`same`,
     `полный_словарь`/`full_map`, `TABLE_228_ADDED`) стоят в таблице парами, убранные в 2.26
     (`TABLE_226_REMOVED`), 0.27 (`machine_version`, `format`, единый `Требует`, `TABLE_227_REMOVED`) и 0.28 (`human или agent по настройке`,
     `то же`, `запуск заново`, `набор`, `проверка`, `Имя`, `полный словарь`, `TABLE_228_REMOVED`) — нет;
  2. русский образец: структурные слова (имена шапки и ключи шапки, заголовки разделов `##`, строки-ключи `- Ключ:` и `Начальное состояние:`,
     заголовки столбцов таблиц, виды состояний в заголовках `###`) есть в таблице в колонке `ru` своего вида;
     английское структурное слово (есть в колонке `en`, нет в `ru`) в русском образце — ошибка;
  3. английский образец: те же структурные слова по колонке `en` (`Initial state:` вместо `Начальное состояние:`);
     русское структурное слово (есть в колонке `ru`, нет в `en`) в нём — ошибка; строка шапки `- language: en` обязательна
     (в русском образце допустима `- language: ru` или её отсутствие, иной язык — ошибка); образцы — Алулы 0.28 (задача 253
     перенесла их скриптом `tools/migrate-alula-228.py` с 0.27, задача 244 — скриптом `tools/migrate-alula-227.py` с 2.26; задача 239 — скриптом `tools/migrate-alula-226.py` с 2.25); внешняя функция в разделе
     `## Внешние функции` — без слов `внешняя функция` (AL-142), подключение — подзаголовком `### Имя` (AL-140);
     формы 0.28 (функция `check_v228`, задача 253): шапка машины `machine`, `revision`, `alula_version`, `language` по порядку, ревизия — целое,
     `alula_version: 0.28`; у библиотек `libs/` (`LIBS`) — `library`, `alula_version`, `language`, ревизии нет; сторона `machine <имя>` без скобок (AL-146);
     записи 0.27 (фраза вратаря, `, запуск заново`, `то же`, второй ключ после `;`, `- Имя:`, `Начальное состояние:` без маркера,
     `полный словарь` из двух слов) — ошибки (AL-148…AL-152);
     `--selftest` портит образцы и библиотеки формами до 0.28 (`MUTATIONS_228`) и ждёт ошибки, правки `CLEAN_228` ошибок не дают;
  4. знаки операторов (спецификация, 1а, AL-42): в блоках кода, строках таблиц и строках-ключах нет знаков `≥`, `≤`, `≠`, `→`, `⇒`, `∈`, `‥`
     (только ASCII: `>=`, `<=`, `!=`, `->`, `=>`, `in`, `..`); в прозе знак `→` допустим; прежняя запись (до 2.18, AL-67…AL-69) — ошибка:
     в заголовке функции `функция имя(…) -> Тип` (`fn`) первый знак `=` после типа результата (если раньше нет `{`
     тела-блока) — не `=>` (тело пишется после `=>`; `==`, `<=`, `>=`, `!=` знаком `=` не считаются); любой знак `->`, кроме
     типа результата после списка параметров функции и в `разбор: примитив[("роль")] -> Тип` (`parse:`), — ветка `выбор` или
     лямбда. Ветка отделяется знаком `=>`, параметры лямбды — вертикальными чертами.
     Проверяются также прежний тип `да/нет`, лишняя связка перед блоком условия, пустая ветка,
     `для`/`for` без блока после выражения
     коллекции, в том числе с двоеточием (AL-72); `пусть`/`let`, после которого до конца привязки (`;`, конец ячейки,
     конец группы, пустая строка) на глубине 0 стоит слово `в`/`in`, — прежние действие и выражение `пусть … в`
     (AL-73, AL-75); блоки проверяются только в местах кода (`code_segments`): блок кода целиком, ячейки столбцов кода
     (`CODE_COLUMNS`; не «примечание»/`note`, не имена и типы), значения строк-ключей кода и вложенный список «При входе»;
     слова внутри строковых литералов не читаются; прежняя запись до 2.19 (AL-76…AL-80, функция `check_v219`): знак `‥`
     вместо `..`; в участках кода — вызов `диапазон(…)` (в английском файле `range(…)`; диапазон пишется `a..b`), макрос
     каталога (`MACROS`), вызванный функцией, а не методом после точки (`фильтр(xs, …)` вместо `xs.фильтр(…)`), и `in {`;
     в ячейке события (столбцы «Событие»/«событие», `Event`/`event`; `event_cells`) — `in {`, образец `ответ: Вар(` и
     сигнал с полями `сигнал(с(`; в участках кода и строках таблиц — пустая `${}` и незакрытая вставка в текстовом
     литерале, литерал со вставкой рядом со знаком набора литералов (`|`, в таблице `\\|`) или внутри `in […]`; литерал
     читается с экранированием `\\` и вложенными литералами во вставке (`string_end`); `in` после `for <имя>` —
     слово цикла, а не множество (`loop_in`); типы выражений во вставке не проверяются (это проверка переводчика
     продукта); пространство вызовов (AL-81, `check_calls`): имя функции (как написано и английское имя по 1а,
     `auto_name`) и примитива (как написано и JSON-имя) не совпадает со словом функции каталога и с `range`, а имя
     функции — с именем примитива (AL-58); имя `новый_ид`/`new_id` со словами каталога не сверяется: это встроенный
     примитив хозяина, он стоит в виде `catalog` таблицы слов, но функцией каталога не является (AL-107); прежняя
     запись до 2.20 (AL-82, функция `check_v220`): в столбце
     «сигналы»/`signals` таблицы «Сторон» — круглая скобка сразу после имени сигнала `засчитан(находки []Находка)`
     (скобки кортежа внутри полей `{ пара (число, текст) }` не в счёт; с 2.20 —
     `засчитан { находки []Находка }`; скобки JSON-имени `имя (X)` ловит проверка 5); в участках кода — альтернатива
     `выбор`/`match` по варианту с полями в круглых скобках: имя варианта с заглавной (или `Тип.Вар`), за ним `(…)` и
     `=>`, `|` или страж `если`/`if` (`Закончен(текст) =>`; с 2.20 — `Закончен { текст } =>`); вызовы функций
     (`Ответ(…)`, `Отказ(…)`, `Пауза(…)`, функции каталога, функции автора) этими признаками не ловятся; прежняя запись
     до 2.21 (AL-83…AL-86, функция `check_v221`): в блоке кода — объявление словом `определение`/`define`
     (`определение имя(`) и строка подключения `определения:`/`definitions:` (AL-83; раздел `## Определения` и шапку
     ловит проверка 2/3 по таблице слов); после заголовка функции — `=>`, за которым первым знаком тела (в той же строке
     или в начале следующей) стоит `{`, и пустое тело-блок `-> Тип {}` (в том числе `{` и `}` на соседних строках)
     (AL-84, `DefHeader`; строковые литералы заголовка не читаются: `=`, `{` внутри `"…"` в счёт не идут); в участках кода — `{`, перед которой нет имени (кроме слов
     `то`/`иначе`/`then`/`else`), с `:` на глубине 0 до первого `;` или закрывающей `}` и без `...` в начале — прежний
     литерал словаря, и пустые `{}` (AL-85, `old_dict`; литерал `{к: з}` сразу после имени формой не отличим от литерала
     записи `Тип { поле: выр }` — его ловит проверка типов переводчика продукта); `..` с пробелом перед `=` (`a.. =b`)
     и `..==` (AL-86); прежняя запись до 2.22 (AL-87…AL-94, функция `check_v222`): в участках кода — `;` на глубине 0
     между ветками `выбор`/`match` (`;` внутри блока ветки `=> { … }` не в счёт), `,` после последней ветки однострочного
     `выбор`, в многострочном — `,` в конце строки ветки, две ветки на строке, ветка на строке `{` или `}` (AL-87, D452); в блоке кода — заголовок `перечисление`/`enum`, где сразу после имени стоит `=`, и элемент
     перечисления, за которым текстовый литерал стоит без `=` (`Эл "значение"`; с 2.22 — `Эл = "значение"`, AL-89);
     в ячейках кода таблиц, значениях строк-ключей кода и вложенном списке «При входе» — `//` вне текстовых литералов
     (комментарий `//` — только в блоках кода и после заголовков `##`/`###`, AL-90; `strip_comment` снимает его в блоках
     кода до всех проверок, `structural` — в заголовках; `//` внутри литерала, `"http://x"`, — текст); в участках кода —
     числовой литерал по правилу D44 Новы, который упирается в букву, цифру или `_` имени (`1__0`, `1_`, `1_e5`, `1e`,
     `1.5_`, `0x1F`; `number_errors`; `_1` — имя, а не число, и этой проверкой не ловится; строка подключения файла
     функций с хешем не читается) (AL-91); в текстовых литералах участков кода и строк таблиц — escape вне закрытого
     списка `\\"`, `\\\\`, `\\$`, `\\n`, `\\t`, `\\r`, `\\0`, `\\u{HEX}` (1–6 знаков, не суррогат и не больше 10FFFF; в
     строке таблицы `\\|` — экранирование ячейки, AL-92; `string_end` с `esc`); в английском файле — цикл `for each` (с 2.22 —
     `for x in xs`) и слова `text`/`float` в позиции типа (с 2.22 — `str`/`f64`, AL-94; позиции типа — тип поля в
     фигурных скобках блока `## Types` и сигнала в столбце `signals`, параметр и тип результата в заголовке `fn`, ячейки
     столбцов `type` и `result`, тип параметра в столбце `parameters`, параметры вида стороны в столбце `kind`; функции
     каталога `text(x)`, `float(x)` и имена полей `text` не ловятся, `old_type_words`); в русском файле — `текст`/`дробное`
     в тех же позициях типа (с 2.22 — `строка`, `вещественное`, AL-95, AL-96; поле, данное и привязка `текст` не ловятся),
     вызов `текст(…)`/`дробное(…)` в участках кода (`OLD_CALL_RU`; с 2.22 — `строка(x)`, `вещественное(x)`), цикл
     `для каждого` и `для x в xs` (`OLD_LOOP_RU`; с 2.22 — `для x из xs`, AL-97), знак `in` вне литералов
     (`IN_WORD_RU`; с 2.22 — `в […]`, AL-100; `в` перед `[` — знак принадлежности, а не прежнее `пусть … в`); в блоке
     кода — объявление `перечисление`/`вариант`/`enum`/`variant` без `тип`/`type` (`OLD_DECL`), `|` перед первой формой
     однострочного `Имя перечисление`, форма в заголовке многострочного или строка формы без `|`, значения у одних
     форм и поля у других (`ENUM_DECL`, AL-99), `=` после имени типа (`TYPE_EQ`), однострочное перечисление со значениями,
     с полями или длиннее 100 знаков (`ONE_LINE_MAX`), перечисление без форм и пустая форма (`| | Х`, `|` без имени;
     `empty_forms`); объявление с отступом читается так же; пустые строки и строки-комментарии между формами и строки
     форм без отступа допустимы, перечисление кончается на первой другой строке; в английском файле — русское `в` в коде
     (`IN_WORD_EN`, AL-100); `//` вне литерала в ячейке события (столбцы прозы — текст, AL-90); голые имена элементов
     перечисления и вариантов без полей (AL-88) скрипт не проверяет: их разрешает проверка типов переводчика продукта;
  4а. убранное событие (AL-38): в строках таблиц нет события `слово(…)` (`word(…)`) — только `сигнал(…)`;
  5. JSON-имена (спецификация, 1а, «JSON-имя», AL-53, AL-58…AL-60) у объявленных имён, которые выходят из машины, — заголовок
     состояния `###`, первый столбец таблиц `## Вход`, `## Данные` (до 2.24 и `## Примитивы`; кроме пути поля `имя[*].поле` и данных
     контракта из вида `readable` таблицы слов), объявления блока кода `## Типы` (тип, элемент перечисления, форма, поле),
     сигналы сторон в столбце `сигналы` «Сторон» (сигнал и его поля) и имя настройки вратаря в виде стороны
     `human или agent по настройке <имя>`: скобок после имени нет (убраны, AL-60); JSON-имя — строка раздела `## Имена`
     (`| имя | JSON-имя |`; уточнённое имя `Тип.Вариант.поле`, `сторона.сигнал` сильнее простого), иначе автоматическое
     (латинское имя — оно само; иначе запись словаря методики `state-machine-glossary.md` (файл остался в Методике, путь задаёт `--glossary` или `ALULA_GLOSSARY`) для всего имени; иначе
     транслитерация с правилом регистра; функции `load_glossary`, `auto_name`); итоговое JSON-имя латинское; строка `## Имена`,
     которая ничего не меняет, — ошибка «лишняя строка»; строка для имени, которого среди объявлений файла нет, — ошибка;
     имя повторено в таблице; JSON-имя строки не латинское; JSON-имена одного пространства (состояния, вместе с состоянием
     подключённой библиотеки «Пауза»; данные; поля входа; типы; поля одной записи или формы; формы одного перечисления с полями;
     элементы одного перечисления; сигналы одной стороны; поля одного сигнала; примитивы; имена настроек) различны; JSON-имена
     данных контракта и библиотеки «Пауза» (`previous`, `call_request_id`, `open_requests`, `stop_reason`, `to_send`, `human_words`)
     заняты в пространстве данных; константы и параметры (пространство 10) скрипт не сверяет — это проверка переводчика продукта;
     разные пространства друг другу не мешают (AL-58); слово имени (часть между `_` и пробелами) — только кириллица или
     только латиница (AL-59);
  5а. словарь (AL-62): хеш нормативной части словаря (функция `dictionary_hash`) равен закреплённому форматом (`DICT_HASH`),
     и спецификация (русская и английская) называет тот же хеш;
  6. самопроверка мутацией (`--selftest`): порча структурного слова, знака оператора (в том числе прежняя запись тела
     функции, ветки `выбор` и лямбды; прежние `диапазон(…)`, макрос функцией, образец события и сигнал с полями в
     круглых скобках, `in {…}`, знак `‥`; пустая и незакрытая вставка, вставка в наборе литералов и в `in […]`; объявление
     сигнала с полями и альтернатива `выбор` в круглых скобках, AL-82; слово `определение`/`define`, раздел
     `## Определения`, строка `определения:`, `=> {` после заголовка функции, литерал словаря и `{}` в фигурных скобках,
     `.. =` и `..==`, AL-83…AL-86; `;` между ветками и `,` после последней ветки `выбор`, `=` после имени перечисления
     и значение элемента без `=`, `//` в ячейке, числа `1__0`, `1_`, `1e`, `1_e5`, неизвестный escape, английские `for each`
     и `text`/`float` в позиции типа, AL-87…AL-94; русские `текст`/`дробное` в позиции типа, вызовы `текст(…)`,
     `дробное(…)`, циклы `для каждого` и `для x в xs`, AL-95…AL-97; прежние объявления перечисления и варианта, `|` перед
     первой формой, смешение значений и полей, `in` в русском файле, AL-99, AL-100), JSON-имени
     (лишняя строка `## Имена`,
     строка для необъявленного, внутреннего или читаемого имени, повтор имени в таблице, нелатинское JSON-имя, скобки
     в объявлении, имя без латинского JSON-имени, два состояния, два данных, два поля одной записи с одним JSON-именем,
     состояние с JSON-именем состояния библиотеки, смешанное слово) в копии образцов «Шага агента» и изменённая запись
     словаря дают ошибку, исправный образец — нет; одно JSON-имя в разных пространствах и смешение письменностей через `_`
     ошибки не дают, так же как комментарий `//` в блоке кода и после заголовка, `"http://x"`, числа `1_000`, `1e-7`,
     `1.5e3`, `2E5`, `1_000.5`, поле кортежа `к.0`, escape закрытого списка, голые имена элементов в `выбор` и `in […]`,
     английские `text(x)` и поле `text`; в копии таблицы слов возвращённый раздел `Концы`, убранный раздел `Выход`, испорченное
     английское слово `КодСбоя` (`FailCod`) и возвращённый вид `kind_param` дают ошибку, исправная таблица — нет.
Пропускает: прозу, имена и значения (кроме проверки 5) и содержимое ячеек таблиц (кроме заголовков и проверок 4, 5).
Чего не проверяет: слова внутри выражений и действий, соответствие английских слов JSON-схеме, правило стиля «имя поля
не совпадает с названием его типа» (спецификация, раздел 2, AL-54; предупреждение — позже), выражение `—` таблицы
«Запрос» (AL-56) и исчерпание развилок по типу (AL-57) — это проверки переводчика продукта.
Функции `load_glossary`, `auto_name`, `declarations`, `json_names` берёт и `check-alula-samples.py` (сверка JSON-имён двух образцов).
Запуск: из корня репозитория `python tools/check-alula-keywords.py [--glossary <путь к state-machine-glossary.md>]` (`--selftest` — с самопроверкой);
код возврата 1 при расхождениях. Путь к словарю методики задаётся аргументом `--glossary` или переменной среды `ALULA_GLOSSARY`
(аргумент сильнее); без него проверка хеша словаря и JSON-имён по словарю пропускается с явным сообщением, а код возврата остаётся кодом
остальных проверок.
"""

import io
import os
import re
import sys

# Поддержка запуска и загрузки по пути через importlib/runpy.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from alula_keyword_expressions import (
        DEF_NAME, EXTERNAL_226, check_operators, check_v219, split_top, strip_comment,
    )
    from alula_keyword_forms import check_removed, check_v220, check_v221, check_v222, check_v228
    from alula_keyword_glossary import LATIN, auto_name, dictionary_hash, load_glossary, mixed_words
    from alula_keyword_cases import CLEAN, CLEAN_228, MUTATIONS, MUTATIONS_228
finally:
    sys.path.pop(0)


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # корень пакета: пути ниже считаются от него
TABLE = 'spec/alula-keywords.tsv'
GLOSSARY = 'state-machine-glossary.md'  # файл остался в Методике: путь задаёт запускающий (`glossary_path`), в сообщениях — имя файла
GLOSSARY_SKIPPED = 'проверка имён по глоссарию пропущена: не задан путь к глоссарию (аргумент --glossary <путь> или переменная среды ALULA_GLOSSARY)'
SPECS = [('spec/alula-spec.md', 'хеш словаря'), ('spec/alula-spec.en.md', 'glossary hash')]
DICT_HASH = '35c571ccda17'  # хеш нормативной части словаря версии 13, закреплённый форматом 2.24 (2.16–2.23: 60383c370415, словарь версии 11) (спецификация, 1а, AL-62)
GLOSSARY_VERSION = 13  # версия словаря (для людей), при которой закреплён хеш; проверка сверяет хеш, а не номер


SAMPLES = [('spec/samples/agent-step.alula.md', 'ru'), ('spec/samples/agent-step.en.alula.md', 'en'),
           ('spec/samples/meeting-definitions.alula.md', 'ru')]
KINDS = ['header', 'section', 'column', 'kind_state', 'key', 'kind_party', 'event', 'destination', 'decl', 'type',
         'expr', 'action', 'operator', 'readable', 'catalog', 'enum_value']
# слова, которые внесла версия 2.26 (AL-137…AL-143): библиотеки, `## Требует`, вшитая библиотека `контракт`, `## Выход`, ключи подключения,
# события стороны, действие `сторона`, тип `КодСбоя` и его десять кодов; строка таблицы — (вид, ru, en)
TABLE_226_ADDED = (
    ('header', 'Библиотека', 'Library'), ('header', 'library', 'library'), ('section', 'Выход', 'Output'),
    ('section', 'Данные движка', 'Engine data'), ('section', 'События стороны', 'Party events'),
    ('column', 'комментарий', 'comment'), ('column', 'параметр', 'parameter'), ('column', 'части', 'parts'),
    ('key', 'Файл', 'File'), ('key', 'Хеш', 'Hash'), ('event', 'часть', 'part'), ('event', 'срок', 'timeout'),
    ('action', 'сторона', 'party'), ('type', 'КодСбоя', 'FailCode'),
    ('enum_value', 'НетРезультата', 'NoResult'), ('enum_value', 'ОтказМодели', 'ModelRefused'),
    ('enum_value', 'СоединениеОборвалось', 'ConnectionLost'), ('enum_value', 'ФормаНеИсправлена', 'FormNotFixed'),
    ('enum_value', 'НетОтветаВСрок', 'Timeout'), ('enum_value', 'ОстановленоЧеловеком', 'StoppedByHuman'),
    ('enum_value', 'ПотолокЗаходов', 'CeilingReached'), ('enum_value', 'ОтмененоРодителем', 'Cancelled'),
    ('enum_value', 'ПредельТокенов', 'MaxTokens'), ('enum_value', 'ПредельЗапросовХода', 'MaxTurnRequests'))
# слова, которые внесла версия 0.27 (AL-144, AL-145): ключи шапки `revision` и `alula_version` (вместо `machine_version` и `format`), три раздела
# требований библиотеки (вместо единого `## Требует`); строка таблицы — (вид, ru, en). AL-146 и AL-147 слов не вносят (вид стороны `machine <имя>`
# без скобок — прежние слова, ключи JSON `kind` и `revision` — не слова файла)
TABLE_227_ADDED = (
    ('header', 'revision', 'revision'), ('header', 'alula_version', 'alula_version'),
    ('section', 'Требует данные', 'Requires data'), ('section', 'Требует стороны', 'Requires parties'), ('section', 'Требует концы', 'Requires ends'))
# слова, которые версия 0.27 убрала: ключи шапки `machine_version` и `format`, единый раздел `Требует` (вид, ru)
TABLE_227_REMOVED = (('header', 'machine_version'), ('header', 'format'), ('section', 'Требует'))
# слова, которые внесла версия 0.28 (AL-148…AL-152): столбцы `настройка`, `разбор` и `заново` сторон и строк, вид
# `свободный_ввод`, ключи `Набор`, `Проверка` и `Экземпляр`, назначение `то_же` и тип `полный_словарь` одним словом
TABLE_228_ADDED = (
    ('column', 'настройка', 'setting'), ('column', 'разбор', 'parse'), ('column', 'заново', 'rerun'),
    ('kind_party', 'свободный_ввод', 'free_input'), ('key', 'Набор', 'Set'), ('key', 'Проверка', 'Check'),
    ('key', 'Экземпляр', 'As'), ('destination', 'то_же', 'same'), ('type', 'полный_словарь', 'full_map'))
# слова, которые версия 0.28 убрала: фраза вратаря `human или agent по настройке` (вид `gatekeeper` и столбец
# `настройка`), назначения `то же` и `запуск заново` (`то_же` и столбец `заново`), вторые ключи `набор` и `проверка`
# (ключи по одному в элементе), ключ `Имя` подключения (`Экземпляр`), тип `полный словарь` из двух слов (вид, ru)
TABLE_228_REMOVED = (
    ('kind_party', 'human или agent по настройке'), ('destination', 'то же'), ('destination', 'запуск заново'),
    ('key', 'набор'), ('key', 'проверка'), ('key', 'Имя'), ('type', 'полный словарь'))
# слова, которые версия 2.26 убрала: столбцы `№` и `пишет`, строка-ключ `Читает`, событие `сразу`, слово `внешняя`, раздел `Концы`
# (теперь `Выход`), шапки файла функций и старого подключаемого файла (теперь библиотека); (вид, ru)
TABLE_226_REMOVED = (
    ('column', '№'), ('column', 'пишет'), ('key', 'Читает'), ('event', 'сразу'), ('decl', 'внешняя'), ('section', 'Концы'),
    ('header', 'Функции'), ('header', 'Фрагмент'))
PAUSE_STATE = 'Pause'  # JSON-имя состояния, которое приносит подключённая библиотека «Пауза» (раздел 9)
# данные контракта и библиотеки «Пауза» — читаемые имена таблицы слов: их JSON-имена (слово `en`) занимают пространство данных (AL-58)
CONTRACT_DATA = ('предыдущее', 'запрос_вызова', 'открытые_запросы', 'остановка', 'к_отправке', 'слова_человека')


def read(name):
    """Файл пакета по пути от его корня (или любой файл по абсолютному пути): текст с LF."""
    return io.open(os.path.join(ROOT, name), encoding='utf-8', newline='').read().replace('\r\n', '\n')


def glossary_path(argv=None, environ=None):
    """Путь к словарю методики: аргумент `--glossary <путь>` или `--glossary=<путь>`, иначе переменная среды `ALULA_GLOSSARY`;
    None, если не задан. Словарь остался в Методике, пакет его не хранит."""
    argv = sys.argv[1:] if argv is None else argv
    environ = os.environ if environ is None else environ
    for i, a in enumerate(argv):
        if a == '--glossary':
            if i + 1 >= len(argv):
                raise SystemExit('--glossary: нужен путь к файлу словаря')
            return argv[i + 1]
        if a.startswith('--glossary='):
            return a[len('--glossary='):]
    return environ.get('ALULA_GLOSSARY') or None


def check_table(text):
    """Возвращает (ошибки, словарь kind -> (ru-множество, en-множество))."""
    errs = []
    lines = text.split('\n')
    while lines and lines[-1] == '':
        lines.pop()
    if not lines or lines[0] != 'kind\tru\ten':
        errs.append('%s:1: первая строка должна быть заголовком `kind<TAB>ru<TAB>en`' % TABLE)
    words = {k: (set(), set()) for k in KINDS}
    pairs = []
    rows = set()
    for n, line in enumerate(lines[1:], 2):
        cells = line.split('\t')
        if len(cells) != 3:
            errs.append('%s:%d: колонок %d, нужно 3' % (TABLE, n, len(cells)))
            continue
        kind, ru, en = cells
        rows.add((kind, ru, en))
        if kind == 'readable':
            pairs.append((ru, en))
        if '' in (kind.strip(), ru.strip(), en.strip()):
            errs.append('%s:%d: пустая ячейка' % (TABLE, n))
            continue
        if kind not in words:
            errs.append('%s:%d: вид `%s` вне закрытого перечня' % (TABLE, n, kind))
            continue
        for col, val, seen in (('ru', ru, words[kind][0]), ('en', en, words[kind][1])):
            if val in seen:
                errs.append('%s:%d: в виде `%s` слово %s `%s` повторено' % (TABLE, n, kind, col, val))
            seen.add(val)
    for k in KINDS:
        if not words[k][0]:
            errs.append('%s: вид `%s` не представлен' % (TABLE, k))
    for kind, ru, en in TABLE_226_ADDED:
        if (kind, ru, en) not in rows:
            errs.append('%s: нет строки `%s %s %s`: её внесла версия 2.26 (AL-137…AL-143)' % (TABLE, kind, ru, en))
    for kind, ru in TABLE_226_REMOVED:
        if kind in words and ru in words[kind][0]:
            errs.append('%s: слово `%s` (вид `%s`) версия 2.26 убрала (AL-137…AL-143)' % (TABLE, ru, kind))
    for kind, ru, en in TABLE_227_ADDED:
        if (kind, ru, en) not in rows:
            errs.append('%s: нет строки `%s %s %s`: её внесла версия 0.27 (AL-144, AL-145)' % (TABLE, kind, ru, en))
    for kind, ru in TABLE_227_REMOVED:
        if kind in words and ru in words[kind][0]:
            errs.append('%s: слово `%s` (вид `%s`) версия 0.27 убрала (AL-144, AL-145)' % (TABLE, ru, kind))
    for kind, ru, en in TABLE_228_ADDED:
        if (kind, ru, en) not in rows:
            errs.append('%s: нет строки `%s %s %s`: её внесла версия 0.28 (AL-148…AL-152)' % (TABLE, kind, ru, en))
    for kind, ru in TABLE_228_REMOVED:
        if kind in words and ru in words[kind][0]:
            errs.append('%s: слово `%s` (вид `%s`) версия 0.28 убрала (AL-148…AL-152)' % (TABLE, ru, kind))
    words['readable_pairs'] = pairs
    return errs, words


def structural(text, lang='ru'):
    """Структурные слова образца: список (номер строки, вид, слово)."""
    initial = r'^(Начальн[^:]*):' if lang == 'ru' else r'^(Initial[^:]*):'
    out = []
    in_code = False
    in_header = True
    lines = text.split('\n')
    for n, line in enumerate(lines, 1):
        if line.startswith('```'):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = re.match(r'^# (\S+):', line)
        if m and n == 1:
            out.append((n, 'header', m.group(1)))
            continue
        m = re.match(r'^## (.+?)\s*$', strip_comment(line))  # `## Раздел     // комментарий` (AL-90)
        if m:
            in_header = False
            out.append((n, 'section', m.group(1)))
            continue
        if in_header:
            m = re.match(r'^- ([a-z_]+):', line)
            if m:
                out.append((n, 'header', m.group(1)))
            continue
        m = re.match(r'^### \S+ — (\S+)(?: \(|\s*$|\s+//)', line)
        if m:
            out.append((n, 'kind_state', m.group(1)))
            continue
        m = re.match(r'^- ([^:`\n]+):', line)
        if m:
            out.append((n, 'key', m.group(1)))
            continue
        m = re.match(initial, line)
        if m:
            out.append((n, 'key', m.group(1)))
            continue
        if line.startswith('|') and n < len(lines) and re.match(r'^\|[-:| ]+\|\s*$', lines[n]):
            for c in line.strip().strip('|').split('|'):
                out.append((n, 'column', c.strip()))
    return out


NEW_ID = {'новый_ид', 'new_id'}  # стандартная внешняя функция (7а) в виде `catalog` таблицы слов: вне сверки AL-81 (AL-107; с 2.25 она одна, время — `событие.момент`)


def check_calls(text, words, name, lang, gloss):
    """Пространство вызовов (1а, AL-81): имя функции (как написано и английское имя по 1а — словарь или
    транслитерация, `auto_name`) и имя примитива (как написано и JSON-имя, `json_names`) не совпадают со словом функции
    каталога ни в одном языке (вид `catalog` таблицы слов) и с `range` (имя вызова диапазона в дереве, AL-76); имена внутри
    пространства различны (AL-58): функция не совпадает с примитивом реестра (сверяются те же написания). Имя
    `новый_ид`/`new_id` со словами каталога не сверяется (AL-107): встроенный примитив хозяина стоит в виде `catalog`
    таблицы слов, но функцией каталога не является."""
    cat = (words['catalog'][0] | words['catalog'][1] | {'range'}) - NEW_ID
    functions = False
    errs, in_code, defs = [], False, []
    for n, line in enumerate(text.split('\n'), 1):
        if line.startswith('```'):
            in_code = not in_code
            continue
        if not in_code and line.startswith('## '):
            functions = line.strip() in ('## Functions', '## Функции')
        m = DEF_NAME.match(line) if in_code else None
        if in_code and functions and '->' in line and not m:
            m = EXTERNAL_226.match(line)
        if m:
            nm = m.group(1)
            defs.append((n, nm, {nm, auto_name(nm, False, gloss)}))
            hit = sorted(defs[-1][2] & cat)
            if hit:
                errs.append('%s:%d: функция `%s` совпадает с функцией каталога `%s` (пространство вызовов, AL-81)' % (
                    name, n, nm, hit[0]))
    readable = words['readable'][0 if lang == 'ru' else 1]
    prims = []
    for n, where, pascal, nm, path, js in json_names(text, lang, gloss, readable)[0]:
        if where != 'примитива':
            continue
        prims.append((n, nm, {nm, js}))
        hit = sorted({nm, js} & cat)
        if hit:
            errs.append('%s:%d: примитив `%s` совпадает с функцией каталога `%s` (пространство вызовов, AL-81)' % (
                name, n, nm, hit[0]))
    for n, nm, names in defs:
        for pn, pnm, pnames in prims:
            hit = sorted(names & pnames)
            if hit:
                errs.append('%s:%d: функция `%s` совпадает с примитивом реестра `%s` (строка %d) по имени `%s`: в пространстве '
                            'вызовов имена различны (AL-58, AL-81)' % (name, n, nm, pnm, pn, hit[0]))
    return errs


def split_name(decl):
    """Разбор объявления `имя остальное`: (имя, скобки после имени или None, остальное); имя может быть из нескольких слов.
    Скобки `имя (X)` убраны из языка (AL-60): находка скобок — ошибка проверки."""
    m = re.match(r'^([^({\["]+?) \(([^()\s]+)\)(.*)$', decl)
    if m:
        return m.group(1).strip(), m.group(2), m.group(3).strip()
    m = re.match(r'^([^({\["]+?)(?=\s*[({\["]|$)(.*)$', decl)
    head = m.group(1).strip()
    if ' ' in head and not decl.startswith(head + '('):  # `имя тип`: имя — первое слово
        head = head.split()[0]
    return head, None, decl[len(head):].strip()


def split_signal(sig):
    """Разбор сигнала стороны `имя[ { поля }]`: имя — всё до первой скобки, может быть из нескольких слов (`остановить
    совещание`); прежние поля в круглых скобках `имя(поля)` (до 2.20, AL-82) разбираются так же, ошибку даёт `check_v220`;
    скобки `имя (X)` убраны (AL-60)."""
    m = re.match(r'^(.+?) \(([A-Za-z_][A-Za-z0-9_]*)\)(.*)$', sig)
    if m:
        return m.group(1).strip(), m.group(2), m.group(3).strip()
    nm = re.split(r'[({]', sig)[0].strip()
    return nm, None, sig[len(nm):].strip()


def declarations(text, lang, readable=()):
    """Объявленные имена, которые выходят из машины (1а): список (номер строки, где, имя-тип?, имя, путь, скобки или None);
    путь — уточнённое имя (`(Тип, Вариант, поле)`, `(сторона, сигнал, поле)`; у состояния, данного, поля входа, типа,
    примитива, настройки — `(имя,)`); сначала заголовки состояний и строки таблиц в порядке файла, затем объявления блока `## Типы`."""
    out = []
    names = ('Вход', 'Данные', 'Внешние', 'Типы', 'Стороны') if lang == 'ru' else ('Input', 'Data', 'External', 'Types', 'Parties')  # 2.24: `## Внешние функции` (первое слово заголовка); объявления внешних функций в блоке кода пока не читаются (TODO(2.24))
    sec_input, sec_data, sec_prim, sec_types, sec_parties = names
    signals_col = 'сигналы' if lang == 'ru' else 'signals'
    kind_col = 'вид' if lang == 'ru' else 'kind'
    setting_col = 'настройка' if lang == 'ru' else 'setting'
    sec, in_code, header, in_variant = None, False, None, False
    decls = []  # (номер строки, объявление, член варианта?) блока типов

    def fields(body, n, where, path):
        for f in split_top(body):
            fn, fj, _ = split_name(f)
            out.append((n, where, False, fn, path + (fn,), fj))

    for n, line in enumerate(text.split('\n'), 1):
        if line.startswith('```'):
            in_code = not in_code
            continue
        if in_code:
            line = strip_comment(line)  # комментарий `//` (AL-90)
            if sec in (sec_prim, 'Tools', 'Инструменты'):  # объявление внешней функции (AL-123): имя выходит в реестр хозяина, как прежняя строка «Примитивов»
                dm = EXTERNAL_226.match(line)  # с 2.26 — без слов `внешняя функция` (AL-142)
                if dm:
                    out.append((n, 'примитива', False, dm.group(1), (dm.group(1),), None))
            if sec == sec_types and line.strip():
                st = line.strip()
                if in_variant:
                    if st == '}':
                        in_variant = False
                    else:
                        decls.append((n, st, True))
                elif (line[0] in ' \t' or st.startswith('|')) and decls:  # строка формы `|` — с отступом или без (AL-99)
                    decls[-1] = (decls[-1][0], decls[-1][1] + ' ' + st, False)
                else:
                    decls.append((n, st, False))
                    in_variant = st.endswith('{') and re.match(r'^(?:вариант|variant) ', st) is not None
            continue
        m = re.match(r'^## (\S+)', line)
        if m:
            sec, header = m.group(1), None
            continue
        m = re.match(r'^### (.+?) — \S+(?: \((\S+)\))?(?:\s|$)', line)
        if m:
            out.append((n, 'состояния', True, m.group(1), (m.group(1),), m.group(2)))
            continue
        if not line.startswith('|'):
            header = None
            continue
        if re.match(r'^\|[-:| ]+\|\s*$', line):
            continue
        cells = [c.strip() for c in re.split(r'(?<!\\)\|', line.strip())[1:-1]]
        if header is None:
            header = cells
            continue
        if sec in (sec_input, sec_data, sec_prim) and header[0] in ('имя', 'name'):
            nm, js, _ = split_name(cells[0])
            if '[*]' not in cells[0] and not (js is None and nm in readable):
                out.append((n, {sec_input: 'поля входа', sec_data: 'данного', sec_prim: 'примитива'}[sec], False, nm, (nm,), js))
        if sec == sec_parties and kind_col in header:
            ki = header.index(kind_col)
            # 0.28 (AL-148): имя настройки вратаря — столбец `настройка` строки вида `gatekeeper`
            if cells[ki] == 'gatekeeper' and setting_col in header:
                s = cells[header.index(setting_col)]
                if s != '—':
                    out.append((n, 'настройки вратаря', False, s, (s,), None))
        if sec == sec_parties and signals_col in header and cells[header.index(signals_col)] != '—':
            party = cells[0]
            for sig in split_top(cells[header.index(signals_col)]):
                nm, js, rest = split_signal(sig)
                out.append((n, 'сигнала', False, nm, (party, nm), js))
                if (rest.startswith('{') and rest.endswith('}')) or (rest.startswith('(') and rest.endswith(')')):
                    fields(rest[1:-1], n, 'поля сигнала', (party, nm))
    owner = None
    for n, d, member in decls:
        if member:
            nm, js, rest = split_name(d)
            out.append((n, 'формы', True, nm, (owner, nm), js))
            if rest.startswith('{') and rest.endswith('}'):
                fields(rest[1:-1], n, 'поля', (owner, nm))
            continue
        # `Имя перечисление Эл = "значение" | Эл`, формы с полями `Эл { поле T }`, многострочно — `| Эл` на строках
        # (AL-99): формы перечисления с полями — «формы» (пространство 6), формы без полей у такого типа — тоже; иначе элементы (7)
        m = re.match(r'^(?:(?:тип|type) )?(\S+(?: \([^()\s]+\))?) (?:перечисление|enum)(?!\S)\s*(.*)$', d)
        if m:
            nm, js, _ = split_name(m.group(1))
            owner = nm
            out.append((n, 'типа', True, nm, (nm,), js))
            body = m.group(2).strip()
            forms = split_top(body[1:] if body.startswith('|') else body, '|')
            variant = any(split_name(f)[2].startswith('{') for f in forms)
            for f in forms:
                fnm, fj, rest = split_name(re.sub(r'(?:=\s*)?"[^"]*"', '', f).strip())
                if variant:
                    out.append((n, 'формы', True, fnm, (nm, fnm), fj))
                    if rest.startswith('{') and rest.endswith('}'):
                        fields(rest[1:-1], n, 'поля', (nm, fnm))
                else:
                    out.append((n, 'элемента перечисления', True, fnm, (nm, fnm), fj))
            continue
        # прежние `перечисление Имя Эл = "значение" | Эл` (2.22 до AL-99) и `вариант Имя { … }` разбираются так же,
        # ошибку даёт `check_v222`
        m = re.match(r'^(?:перечисление|enum) (\S+(?: \([^()\s]+\))?)(?:\s*=(?!=))?\s*(.*)$', d)
        if m:
            nm, js, _ = split_name(m.group(1))
            owner = nm
            out.append((n, 'типа', True, nm, (nm,), js))
            for el in split_top(re.sub(r'(?:=\s*)?"[^"]*"', '', m.group(2)), '|'):
                en_, ej, _ = split_name(el)
                out.append((n, 'элемента перечисления', True, en_, (nm, en_), ej))
            continue
        m = re.match(r'^(?:(?:тип|type|вариант|variant) )?(.+?) \{(.*)$', d)
        if m:
            nm, js, _ = split_name(m.group(1))
            owner = nm
            out.append((n, 'типа', True, nm, (nm,), js))
            body = m.group(2).strip()
            if body.endswith('}'):
                fields(body[:-1], n, 'поля', (nm,))
    return out


def names_table(text, lang):
    """Строки раздела `## Имена` (`## Names`): список (номер строки, имя или уточнённое имя, JSON-имя)."""
    title = 'Имена' if lang == 'ru' else 'Names'
    rows, sec, in_code, header = [], None, False, None
    for n, line in enumerate(text.split('\n'), 1):
        if line.startswith('```'):
            in_code = not in_code
            continue
        if in_code:
            continue
        if line.startswith('## '):
            sec, header = strip_comment(line)[3:].strip(), None  # `## Имена     // комментарий` (AL-90)
            continue
        if sec != title or not line.startswith('|') or re.match(r'^\|[-:| ]+\|\s*$', line):
            continue
        cells = [c.strip() for c in re.split(r'(?<!\\)\|', line.strip())[1:-1]]
        if header is None:
            header = cells
            continue
        if len(cells) == 2:
            rows.append((n, cells[0], cells[1]))
    return rows


def json_names(text, lang, gloss, readable=()):
    """JSON-имена объявлений (1а, AL-60): (список (номер строки, где, имя-тип?, имя, путь, JSON-имя), ошибки таблицы `## Имена`
    списком (номер строки, текст)). Строка с уточнённым именем (путём) сильнее строки с простым именем; имя без строки —
    автоматическое JSON-имя."""
    decls = declarations(text, lang, readable)
    rows, errs = {}, []
    for n, key, js in names_table(text, lang):
        path = tuple(p.strip() for p in key.split('.'))
        if path in rows:
            errs.append((n, 'имя `%s` повторено в `## Имена` (строка %d)' % (key, rows[path][0])))
            continue
        rows[path] = (n, js)
        if not LATIN.match(js):
            errs.append((n, 'JSON-имя `%s` строки `## Имена` у `%s` не латинское' % (js, key)))
    without = {p: [] for p in rows}  # строка -> имена, которые её объявления получили бы без неё
    out = []
    for n, where, pascal, nm, path, _ in decls:
        auto = auto_name(nm, pascal, gloss)
        full, bare = rows.get(path), rows.get((nm,))
        if full is not None:
            without[path].append(bare[1] if bare is not None and len(path) > 1 else auto)
            final = full[1]
        elif bare is not None:
            without[(nm,)].append(auto)
            final = bare[1]
        else:
            final = auto
        out.append((n, where, pascal, nm, path, final))
    names = {d[3] for d in decls}
    paths = {d[4] for d in decls}
    for path, (n, js) in rows.items():
        known = (path[0] in names) if len(path) == 1 else (path in paths)
        if not known:
            errs.append((n, 'строка `## Имена` для `%s`: такого объявления в файле нет (внутренние и читаемые имена в таблицу '
                            'не пишутся, AL-60)' % '.'.join(path)))
        elif all(alt == js for alt in without[path]):
            errs.append((n, 'лишняя строка `## Имена` у `%s`: `%s` — имя, которое объявление получает без неё (AL-60)' % (
                '.'.join(path), js)))
    return out, errs


def namespace(where, path):
    """Пространство различимости JSON-имени (1а, AL-58): вид объявления и путь без последнего имени."""
    return (where,) + tuple(path[:-1])


def check_json_names(text, words, name, lang, gloss, contract=None):
    """JSON-имена имён, которые выходят из машины (AL-53, AL-58…AL-60); `contract` — JSON-имена данных контракта и библиотеки «Пауза»."""
    errs = []
    readable = words['readable'][0 if lang == 'ru' else 1]
    for n, where, pascal, nm, path, js in declarations(text, lang, readable):
        if js is not None:
            errs.append('%s:%d: скобки `(%s)` после имени %s `%s`: скобки убраны, JSON-имя пишется в `## Имена` (AL-60)' % (
                name, n, js, where, nm))
        for w in mixed_words(nm):
            errs.append('%s:%d: в слове `%s` имени %s `%s` смешаны кириллица и латиница: смешивать можно только через `_` '
                        'или пробел (AL-59)' % (name, n, w, where, nm))
    # без словаря (gloss is None) автоматическое JSON-имя не построить: проверки по JSON-именам пропущены (сообщение — в main)
    names, table_errs = json_names(text, lang, gloss, readable) if gloss is not None else ([], [])
    errs += ['%s:%d: %s' % (name, n, e) for n, e in table_errs]
    for n, key, js in names_table(text, lang):
        for part in key.split('.'):
            for w in mixed_words(part):
                errs.append('%s:%d: в слове `%s` имени `%s` смешаны кириллица и латиница (AL-59)' % (name, n, w, key))
    spaces = {}
    if re.search(r'^(?:Пауза|Pause)\(|^### (?:Пауза|Pause)\s*$', text, re.M):  # состояния библиотеки «Пауза» входят в пространство состояний машины (AL-58; 2.26 — подзаголовок `### Пауза`, AL-140)
        spaces[('состояния',)] = {PAUSE_STATE: 'состояния библиотеки «Пауза»'}
    spaces[('данного',)] = {js: 'данного контракта или библиотеки' for js in (contract or ())}
    for n, where, pascal, nm, path, js in names:
        if not LATIN.match(js):
            errs.append('%s:%d: у %s `%s` JSON-имя `%s` не латинское: нужна строка в `## Имена` (AL-60)' % (name, n, where, nm, js))
        space = spaces.setdefault(namespace(where, path), {})
        if js in space:
            errs.append('%s:%d: JSON-имя `%s` у %s `%s` уже у %s: коллизия в одном пространстве (AL-58)' % (
                name, n, js, where, '.'.join(path), space[js]))
        space.setdefault(js, '%s `%s` (строка %d)' % (where, '.'.join(path), n))
    return errs


def check_sample(text, words, name, lang, gloss):
    contract = [en for ru, en in words['readable_pairs'] if ru in CONTRACT_DATA] if 'readable_pairs' in words else []
    errs = check_operators(text, name) + check_v219(text, name, lang) + check_v220(text, name, lang) + check_v221(text, name, lang) + check_v222(text, name, lang) + (check_calls(text, words, name, lang, gloss) if gloss is not None else []) + check_removed(text, name) + check_v228(text, name) + check_json_names(text, words, name, lang, gloss, contract)
    own = {k: v[0 if lang == 'ru' else 1] for k, v in words.items() if k in KINDS}
    other = {k: v[1 if lang == 'ru' else 0] for k, v in words.items() if k in KINDS}
    declared = re.search(r'^- language: (\w+)\s*$', text, re.M)
    if lang == 'en' and not (declared and declared.group(1) == 'en'):
        errs.append('%s:1: в английском образце нет строки шапки `- language: en`' % name)
    if lang == 'ru' and declared and declared.group(1) != 'ru':
        errs.append('%s:1: в русском образце объявлен `- language: %s`' % (name, declared.group(1)))
    for n, kind, word in structural(text, lang):
        if word in own[kind]:
            continue
        if word in other[kind]:
            errs.append('%s:%d: %s слово `%s` (вид `%s`) в %s образце' % (
                name, n, 'английское' if lang == 'ru' else 'русское', word, kind, 'русском' if lang == 'ru' else 'английском'))
        else:
            errs.append('%s:%d: слова `%s` (вид `%s`) нет в таблице, колонка %s' % (name, n, word, kind, lang))
    return errs


def check_dictionary(gtext, specs):
    """Хеш словаря равен закреплённому форматом, и спецификация называет его (AL-62); `specs` — список (имя, текст, слово)."""
    errs = []
    h = dictionary_hash(gtext)
    if h != DICT_HASH:
        errs.append('%s: хеш нормативной части словаря %s, формат закрепил %s: словарь изменён без смены формата (AL-62)' % (
            GLOSSARY, h, DICT_HASH))
    for name, text, word in specs:
        if ('%s `%s`' % (word, DICT_HASH)) not in text:
            errs.append('%s: нет записи «%s `%s`» (раздел 1а, AL-62)' % (name, word, DICT_HASH))
    return errs


MUTATED = {'spec/samples/agent-step.alula.md', 'spec/samples/agent-step.en.alula.md'}
# библиотеки пакета (раздел 9), формы 0.27 которых сверяются: шапка и разделы требований (AL-144, AL-145)
LIBS = [('libs/pause.alula.md', 'ru'), ('libs/pause.en.alula.md', 'en'), ('libs/cycle_arithmetic.alula.md', 'ru'),
        ('libs/cycle_arithmetic.en.alula.md', 'en')]


def selftest_v228(words, gloss):
    """Формы 0.28 (AL-144…AL-146, AL-148…AL-152): каждая порча `MUTATIONS_228` замечена, ни одна правка `CLEAN_228` ошибки не даёт."""
    bad = []
    for cases, want in ((MUTATIONS_228, True), (CLEAN_228, False)):
        for name, lang, what, a, b in cases:
            text = read(name)
            if a not in text:
                bad.append('самопроверка 0.28 (%s): файл не содержит заменяемого (%s)' % (name, what))
                continue
            clean = set(check_sample(text, words, name, lang, gloss))
            e = [x for x in check_sample(text.replace(a, b, 1), words, name, lang, gloss) if x not in clean]
            if want and not e:
                bad.append('самопроверка 0.28 (%s): порча не замечена (%s)' % (name, what))
            if not want and e:
                bad.append('самопроверка 0.28 (%s): ложная ошибка (%s): %s' % (name, what, e[0]))
    return bad


def selftest(sample, words, name, lang, gloss):
    errs = check_sample(sample, words, name, lang, gloss)
    if errs:
        return ['самопроверка (%s): исправный образец не прошёл: %s' % (lang, errs[0])]
    if name not in MUTATED:
        return []
    bad = []
    for what, a, b in MUTATIONS[lang]:
        if a not in sample:
            bad.append('самопроверка (%s): образец не содержит заменяемого (%s)' % (lang, what))
            continue
        if not check_sample(sample.replace(a, b, 1), words, name, lang, gloss):
            bad.append('самопроверка (%s): порча не замечена (%s)' % (lang, what))
    for what, a, b in CLEAN[lang]:
        if a not in sample:
            bad.append('самопроверка (%s): образец не содержит заменяемого (%s)' % (lang, what))
            continue
        e = check_sample(sample.replace(a, b, 1), words, name, lang, gloss)
        if e:
            bad.append('самопроверка (%s): ложная ошибка (%s): %s' % (lang, what, e[0]))
    return bad


def selftest_table(text):
    """Таблица 2.26 (AL-137…AL-143): возвращённый раздел `Концы`, убранный раздел `Выход`, испорченное английское слово `КодСбоя`
    и возвращённый вид `kind_param` — ошибка; исправная таблица — нет."""
    a = 'section\tВыход\tOutput\n'
    b = 'type\tКодСбоя\tFailCode\n'
    if a not in text or b not in text:
        return ['самопроверка таблицы слов: нет заменяемой строки']
    if check_table(text)[0]:
        return ['самопроверка таблицы слов: исправная таблица не прошла']
    bad = []
    if not check_table(text.replace(a, 'section\tКонцы\tEnds\n', 1))[0]:
        bad.append('самопроверка таблицы слов: раздел `Концы` вместо `Выход` не замечен')
    if not check_table(text.replace(a, '', 1))[0]:
        bad.append('самопроверка таблицы слов: таблица без раздела `Выход` не замечена')
    if not check_table(text.replace(b, 'type\tКодСбоя\tFailCod\n', 1))[0]:
        bad.append('самопроверка таблицы слов: испорченное английское слово `КодСбоя` не замечено')
    if not check_table(text + 'kind_param\tсигнал\tsignal\n')[0]:
        bad.append('самопроверка таблицы слов: возвращённый вид `kind_param` не замечен')
    return bad


def selftest_dictionary(gtext, specs):
    """Изменённая запись словаря без смены формата — ошибка (AL-62)."""
    a = '| `число_повторов` | `retry_count` |'
    if a not in gtext:
        return ['самопроверка словаря: нет заменяемой записи']
    if check_dictionary(gtext, specs):
        return ['самопроверка словаря: исправный словарь не прошёл']
    if not check_dictionary(gtext.replace(a, '| `число_повторов` | `retries` |', 1), specs):
        return ['самопроверка словаря: изменённая запись не замечена']
    return []


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    table = read(TABLE)
    errs, words = check_table(table)
    gpath = glossary_path()
    if gpath is None:
        gtext, gloss, version = None, None, None
        print(GLOSSARY_SKIPPED)
    else:
        if not os.path.isfile(gpath):
            print('%s: файла словаря нет (--glossary / ALULA_GLOSSARY)' % gpath)
            return 1
        gtext = read(os.path.abspath(gpath))
        gloss, version = load_glossary(gtext)
    specs = [(n, read(n), w) for n, w in SPECS]
    if gtext is not None:
        errs += check_dictionary(gtext, specs)
    for name, lang in SAMPLES:
        sample = read(name)
        errs += check_sample(sample, words, name, lang, gloss)
        if '--selftest' in sys.argv and gloss is not None:
            errs += selftest(sample, words, name, lang, gloss)
    for name, lang in LIBS:  # библиотеки пакета: формы 0.27 (полная сверка образца — у машин)
        errs += check_v228(read(name), name)
    if '--selftest' in sys.argv:
        if gtext is not None:
            errs += selftest_dictionary(gtext, specs)
        else:
            print('самопроверка образцов и словаря пропущена: не задан путь к глоссарию')
        errs += selftest_table(table)
        errs += selftest_v228(words, gloss)
    for e in errs:
        print(e)
    rows = sum(len(words[k][0]) for k in KINDS)
    if gtext is None:
        print('таблица слов: %d строк, %d видов; словарь: не проверялся (нет пути к глоссарию); образцов: %d; расхождений: %d' % (
            rows, len(KINDS), len(SAMPLES), len(errs)))
    else:
        print('таблица слов: %d строк, %d видов; словарь версии %s: %d имён, хеш %s; образцов: %d; расхождений: %d' % (
            rows, len(KINDS), version, len(gloss), dictionary_hash(gtext), len(SAMPLES), len(errs)))
    return 1 if errs else 0


if __name__ == '__main__':
    sys.exit(main())
