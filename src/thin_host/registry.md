# Реестр пакета: универсальные инструменты тонкого хозяина

Канонический источник 13 универсальных инструментов тонкого хозяина (эпик «Тонкий хозяин в пакете», задача 118 методики, П-1; REQ-1). Сигнатуры и классы — дословно из реестра методики `alula-machines/registry.md` (строки «Tools»); типы — словами дерева 0.33 (`str`, `int>=0`), реестр методики обновляется тем же коммитом-спутником, минус ядро-4 (issue_token, verify_token, journal_write, release_lock — контракты типизированы объектами методики, остаются в методике). Классы — по host-spec задачи 111 (volatile — читающие, acting — пишущие и процессы, pure — sha256). Инструмент `new_id` — язык (раздел 7а). Актинг-инструменты исполняются только через outbox-хост эффектов (интент + receipt, устойчивая идентичность, права на submit и replay, unknown ≠ успех).

Форма — раздел 7 спецификации Алулы: имена — JSON-имена; типы — как пишет дерево `machine/2`; `\|` внутри ячейки — знак `|`; `—` — пусто. Файл читает `parse_registry_table` пакета; страж методики (задача 103, М-1) сверяет эти 13 строк построчно с реестром методики.

Пути (`path`, `from`, `to`, `dir`, `log_path`) разрешаются в дереве хозяина. С П-2а дерево может быть лесом независимых точек монтирования (имя → папка): при нескольких точках имя точки — первый сегмент пути, а голый путь — сбой шага; при одной точке грамматика прежняя. Реестр — 13 строк — от точек не меняется: это host API, а не язык.

## Tools

| name | parameters | result | class | reads | writes |
|---|---|---|---|---|---|
| read_file | path: str | str | volatile | — | — |
| write_file | path: str; content: str | — | acting | — | objects: the file |
| move_file | from: str; to: str | — | acting | — | objects: the moved file |
| delete_file | path: str | — | acting | — | objects: the deleted file |
| file_exists | path: str | bool | volatile | objects: the file | — |
| list_dir | path: str | []str | volatile | objects: the folder | — |
| start_process | command: str; dir: str; log_path: str | int>=1 | acting | — | objects: the process and its log |
| stop_process | pid: int>=1 | — | acting | — | objects: the process |
| process_running | pid: int>=1 | bool | volatile | objects: the process | — |
| run_command | command: str; dir: str | ExecResult | acting | — | — |
| acquire_lock | path: str; token: str | bool | acting | — | objects: the lock |
| parse_agent | instruction: str; input: str | str | volatile | service: the cheap agent | — |
| sha256 | text: str | str | pure | — | — |

## Services

Записи сервисов вида стороны `сервис` (0.33, AL-161) — профиль реестра хозяина пакета `alula-services/1` (именованный формат данных хоста, проверяется строго): таблица `service | input | result | endpoint | method | headers | idempotency`, строка находится по идентификатору стороны машины; `input` — запись из `## Types` (её поля — поля запроса обращения), `result` — тип результата оттуда же; типы пишутся словами дерева 0.33 (`str`, `int>=0`) — так же, как 13 строк инструментов выше (сверяются с реестром методики дословно; реестр методики обновляется тем же коммитом-спутником, чтение `text` остаётся до 0.34); `endpoint`, `method`, `headers`, `idempotency` — транспорт и политика хозяина, язык читает только контракт. Адрес в тексте машины не пишется; типы записи, которые использует контракт, входят в дерево машины. Записи нет — сторона не загружается. Пример строки (код, не действующая запись):

```str
| address | Address | Answer | http://127.0.0.1:8080/lookup | POST | — | request_id |
```

## Types

| type | kind | members |
|---|---|---|
| ExecResult | record | code: int; stdout: str |
