# Почему машина выбрала строку

```sh
alula explain examples/retry.alula.md probes/inspect/snapshot.json probes/inspect/start.json
python3 -I probes/explain/proof.py "$ALULA_CLI"
```

Для JSON добавьте --json. Передайте снимок до события. Принимаются состояние
машины, снимок движка или inst.snapshot с совпадающими номерами шага.
Объяснение заново вычисляет один шаг на заданных входах в памяти.
Из одной строки журнала оно не восстанавливает недостающие данные.

В checks записаны проверенные строки в порядке выполнения. chosen означает
выбранную строку, guard_true и guard_false — результаты условий, guard_error
означает ошибку вычисления. При pattern_false событие не подошло, при skipped
предыдущая строка уже решила выбор. В обоих случаях условие не вычислялось.
no_row означает отсутствие совпадений в просмотренном списке.

Отчёт показывает имена состояний и виды заказов. Значения входа, полей и тела
запросов в него не включаются. Для подробного снимка на доверенных данных есть
inspect. Применяется сценарный хозяин, внешние действия не отправляются.

## Поиск причин в истории: `probes/explain/lookup.py`

Задача 183, `explain` по истории. История — документ `probes/compare/README.md`; машина берётся
из закреплённого (по отпечатку) источника выбранной стороны, факты — из событий. Шаги 0..N
повторяются настоящими `alula inspect --json` и `alula explain --json` в закрытом временном
каталоге, без отправок и без изменения файлов истории, источника и реестра.

```sh
export ALULA_CLI=/absolute/path/to/alula
python3 -I probes/explain/lookup.py --history probes/compare/history.json --side old --step 2 --cli "$ALULA_CLI"
python3 -I probes/explain/test_lookup.py                  # ALULA_CLI=... выбирает CLI
```

Отчёт (JSON) отвечает на три вопроса о шаге N.

- **Почему выбрана строка.** `checks` — исходы explain по каждой строке; `not_evaluated`
  повторяет строки с `pattern_false` и `skipped`: их условие не вычислялось, и их нельзя читать
  как ложное условие. `no_row` — ни одна строка списка не подошла.
- **Откуда факты.** `causes` для состояния, каждого данного и счётчика называет шаг истории, после
  которого факт имеет значение, которое читает шаг N (`created`, если шаг застал факт
  отсутствующим: так старт создаёт данные), или `initial`, если факт был в первом снимке и ни один
  шаг истории его не задал. Для ответа — запрос и шаг его отправки. Значения не печатаются.
- **Чего история не показывает.** `gaps`: `fact_before_history` (факт из первого снимка, который
  никакой шаг не задал), `history_truncated` (история короче реального прогона), `condition_error`,
  `not_reached` с `response_unbound` и причиной из сравнения, когда у ответа нет запланированной
  отправки.

Если шаги истории несут `recorded` с состоянием реального прогона (`"recorded": {"state": "Review"}`),
повтор каждого шага до N сверяется с ним; расхождение — `verification.mismatches`.

| Код | Значение |
| --- | --- |
| 0 | Шаг объяснён, пробелов нет. |
| 1 | Повтор расходится с записанным прогоном. |
| 2 | Отказ до повтора (история, отпечаток, команда). |
| 3 | Объяснён с пробелами либо шаг не достигнут. |

Ограничения. Решение сверяется с реальным переходом только там, где история записала `recorded`;
без него `verification.recorded` равно `false`. Обе машины берутся из истории (`versions.*.path`),
поэтому командная строка не может подставить другую. Журнал хозяина инструмент не читает: факт,
который есть только в журнале, остаётся пробелом.

## Local executor evidence

Run `python3 -I probes/explain/journal.py .alula/ID --step 4` on a quiescent
private instance. The step is the engine step in inst.events, independent of
the zero-based history index. The snapshot pins and trace must match. A
missing, repeated or torn record returns 3. A sent marker alone cannot prove
that a remote service applied the operation. Run journal_proof.py with the CLI.
