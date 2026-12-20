<!-- Нормативная карта волны 0.33. Принята владельцем 2026-11-26 (блоб 3b8a321d9a85c2a21ac39ef9d185bc335d18fe1b). Коммит заменяет якорь-хеш: ссылка на эту запись = приёмка. -->

# Переработка сервиса для production: Алула 0.33

Статус 2026-11-22: дизайн A–F принят методикой с уточнениями; эта конкретизация отправляется на сверку до реализации. Непубликованный кандидат d030564 не соответствует цели. Предыдущая карточка a405d13 и приёмки F1–F6/D1/D2 — история, не доказательство готовности этой переработки. Публикация и теги остановлены.

Слово владельца: «цель — переработать сервис по согласованным шести пунктам, форму контракта и синтаксис согласуй с методикой»; «цель должна быть выполнена без упрощений как для прода».

The candidate extension for an explicit host-local provider is specified in
[Local service binding](local-service-binding.md). The HTTP binding remains defined below.

## Полный объём

1. Одна грамматика типов и сигнатур машины и реестра.
2. Типизированный контракт отдельно от HTTP-привязки хозяина.
3. Асинхронное исполнение с действительными сроками и отменой.
4. Долговечные исходы, восстановление и безопасные повторы с идентичностью экземпляра.
5. Полноценный HTTP/HTTPS через нативные пакеты Nova, без частичного TCP-парсера.
6. Один источник правил видов и типов; исправление D2 целым классом.

Версия непубликованной нормы языка остаётся 0.33. Отдельные версии: registry_version=2, bindings_version=1, artifact/2, service-call/2. Старые форматы импортируются только явным legacy-режимом/миграторами. Поддержка 0.32 не означает терпимость слов в дереве 0.33 или эвристическое чтение старого реестра. Локальный семиколоночный Services — отменённый черновик.

## A. Реестр v2 и общий парсер

```markdown
# Host registry

- registry_version: 2
- alula_version: 0.33
- language: en

## Types

~~~alula
 type Request { prompt str, count int }
 type Answer { text str }
~~~

## Tools

~~~alula
read_file(path str) volatile -> str
write_file(path str, content str) acting
sha256(text str) -> str
~~~

## Tool metadata

| name | reads | writes |
|---|---|---|
| read_file | — | — |
| write_file | — | objects: the file |
| sha256 | — | — |

## Services

| id | input | result |
|---|---|---|
| address | Request | Answer |
```

В настоящем документе вместо ~~~ используется обычный Markdown code fence. RU: language=ru; разделы Типы, Инструменты, Метаданные инструментов, Сервисы; колонки имя/читает/пишет и ид/вход/результат. Объявления буквально той же грамматики Алулы: `тип Запрос { prompt строка, count число }`, `read_file(path строка) изменчивая -> строка`. Чистый класс — отсутствие слова. Класс не дублируется в метаданных.

Все три строки шапки обязательны. Неизвестная версия, язык или ключ структурной шапки — отказ с местом. Ровно одна строка metadata на каждое объявление инструмента: пропуск, дубль, неизвестное имя — отказ. Пустые reads/writes — явное `—`; сохраняется действующая грамматика метаданных, включая `objects: the file`. Это не вторая грамматика типа и не новый DSL эффектов.

**Имена реестра (0.34.1, дополнение A).** В реестре версии 2 есть раздел `## Имена` (в английском реестре `## Names`) — таблица `| имя | JSON-имя |` (англ. `| name | json_name |`) по образцу одноимённого раздела машины. Типы, формы и поля объявляются в `## Типы` так, как их пишет хозяин (в том числе по-русски); строка раздела даёт объявлению его латинское JSON-имя `[A-Za-z_][A-Za-z0-9_]*`: тип — простым именем, форму — `Тип.Форма` или простым именем, поле — `Тип.поле`, `Тип.Форма.поле` или простым именем. Полное имя сильнее простого; простая строка переименовывает каждое объявление с таким именем. Ссылки в сигнатурах инструментов и в строках `## Сервисы` пишутся именами так, как они объявлены в файле; контракт (типы, поля, места замороженного контракта, JSON запроса) получает JSON-имена и равен контракту английского реестра с теми же именами. Отказ с местом строки: имя без объявления в файле (включая `Форма.поле` без типа), повтор имени, JSON-имя не латинского вида, слово из двух алфавит (AL-59), пустая часть имени, строка, которая ничего не меняет (AL-60), два объявления одного набора (типы, формы одной формы перечисления, поля одной записи или формы) с одним JSON-именем; посторонняя строка в разделе. Реестр без раздела читается как прежде — имена остаются как написаны. Наборы остаются пространствами имён: одноимённый (по JSON-имени) тип производного набора замещает включённый, как делает написанное имя. Имена инструментов и их параметров раздел не переименовывает.

Общий модуль синтаксиса ниже machine_text возвращает AST с исходными местами: тип-выражение, запись, enum/variant, сигнатура инструмента. Имена разрешаются следующим общим семантическим проходом; AST не зависит от построителя JSON и TxCx. Нормативные слова RU/EN подключаются данными. Машина и реестр используют один parser и одинаковые AST-фикстуры, не два parser с общей обёрткой. Обязательны ограничения, enum со значениями и формы с полями, литеральные наборы, optional/list/map/full_map/tuple, DecodeOutcome, tail-параметры — без урезания. Парсер типового выражения JSON-провода использует ту же типовую AST-модель и version-aware разрешение слов; quoted text/float остаются значениями. Вторичный hv_tree_words удаляется.

## B/D. Контракт, имена и freeze

ServiceParty/сервис/service сохраняется видом стороны. Slot контракта находится только точным party.id в Services; slot привязки — тем же service_id в явно выбранном bundle. Ни отображаемое имя, ни тип, endpoint или порядок строк не участвуют в поиске. Дубли id запрещены.

Input — запись, в том числе пустая; result — любое поддержанное выражение общей грамматики (`[]Answer` тоже). Таблица не создаёт отдельного синтаксиса типов. Строка стороны машины сохраняет восемь колонок, разбор необязателен; запрещены профиль, сигналы, части/ход выполнения, стриминг, подписки и Form returns, включая явный 0. Счётчик обязателен.

Compile требует контракт, не HTTP-привязку. В дерево включаются вид, поля входа, результат и транзитивное замыкание использованных типов. Структурное сравнение сохраняет номинальную идентичность, порядок полей/форм и ограничения. Равные объявления объединяются, различающиеся с тем же именем — отказ с местами обеих деклараций — в пределах ОДНОГО пространства имён: безымянный набор и каждый именованный набор реестра — отдельные пространства имён. Именованный набор объявляет включение явно (строкой «включает: <набор>» / includes); одноимённый тип включающего набора замещает одноимённый включённого — замещение безусловно, структурная совместимость не требуется (допустимо предупреждающее сообщение, если замещение не делит ни одного поля — признак опечатки). Имя разрешается только внутри выбранного набора; порядок наборов и строк ни на что не влияет. Номинальная идентичность типа включает набор: в замороженном контракте и contract_id тип квалифицируется набором (например, runner:Finding). Повтор имени внутри одного набора — всегда отказ; диагностика называет имена обоих наборов и оба места. Правило «свои важнее» удаляется. Load сравнивает frozen контракт с реестром, а не перезаписывает его; несовместимость — отказ до сети. Неиспользуемые сервисы не меняют contract_id.

До запуска выбирается bundle; на каждую используемую service_id нужна ровно одна совместимая разрешённая binding. Authority хозяина проверяет provider/endpoint/метод и secret references; наличие декларации не даёт права. Несколько профилей выбираются явно, fallback первого подходящего нет. Machine-party сохраняет отдельный lookup по имени вызываемой машины.

## C. Bundle привязок v1

Входной документ bundle — форматируемый строгий UTF-8 JSON без BOM, duplicate/unknown keys, unpaired surrogates и trailing bytes. Canonicalizer получает decoded значения и выдаёт единственный byte encoder, описанный ниже (F1); форматирование входного документа не входит в identity. Object keys сортируются по Unicode code point; массив bindings сортируется уникально по service_id. Timeout/limits/versions — целые; machine и mapping.config допускают f64 по общей grammar и схеме адаптера. Только используемые bindings входят в ArtifactSourceV2.

Каждая HTTP-binding содержит ровно:

- service_id, provider_kind=`http`, endpoint, method;
- request_mapping и response_mapping: `{id, version, implementation_digest, schema_digest, config}`;
- headers: упорядоченный список `{name, value}` только несекретных значений;
- secret_refs: упорядоченный список `{header, reference}`; значения разрешаются только при исполнении;
- timeout: `{connect_ms, total_ms}`; целые положительные миллисекунды;
- limits: `{header_bytes, encoded_body_bytes, decoded_body_bytes}`; положительные целые;
- retry_policy: `{mode, evidence_ref, operation_id}`;
- tls: `{trust, trust_ref, trust_material_digest, client_identity_ref}`;
- redirects: `{max_hops, allowed_origins}`;
- proxy: `{mode, endpoint, secret_ref}`.

Envelope ровно `{bindings_version:1, bindings:[...]}`. Конфликт секретного и несекретного header — отказ. Сырые Authorization/Cookie и значения credentials в headers bundle запрещены; только secret_refs. Header имена сравниваются HTTP case-insensitive, CR/LF/NUL в имени/значении запрещены. Proxy только явно выбранный (ambient credentials не подхватываются). Redirect по умолчанию запрещён; при разрешении — bounded hops, список origins, запрет HTTPS→HTTP и пересылки credentials на иной origin. Небезопасная TLS-проверка не поддерживается production API. Trust-ref указывает на закреплённый набор доверия/его fingerprint, а не произвольный mutable файл без идентичности.

Mapping — зарегистрированный типизированный адаптер хозяина, а не произвольный код в JSON. Config валидируется схемой адаптера до сети. Implementation digest и version закрепляют интерпретацию config. Request adapter получает typed input, формирует URL query/path/body и разрешённые headers; response adapter получает HTTP status/headers/body и возвращает typed result либо предметный отказ. Не каждый 4xx/5xx автоматически no_result. Ошибка декодирования/несовместимый результат после подтверждённого HTTP-ответа — определённый protocol/adapter отказ, не основание повторить эффект.

Transport сохраняет полный ответ в защищённом outcome storage: режим доступа ограничен principal исполнителя, шифрование секретных данных at rest, явная retention. Сверх лимита — определённый отказ/UNKNOWN в зависимости от доказанного внешнего эффекта; никогда успешный усечённый ответ. Открытый журнал получает только ключи, версии, fingerprints и безопасные reason codes, не body/headers/credentials.

## ArtifactSourceV2 и точные байты artifact/2

API: `artifact_id(source ArtifactSourceV2)`. Source содержит executor, machine, libraries, registry, journal, bindings. Registry/journal — точные UTF-8 байты исходных документов; их редакционная правка меняет сборку. Machine — канонический JSON compiled tree; libraries — canonical JSON списка `{hash,name}`, уникально отсортированного по name. Bindings — канонический JSON использованного bundle v1. Runtime call keys/receipts/секретные значения в source не входят.

Framing:

1. ASCII `alula-artifact`, затем один byte 00.
2. u32 big-endian 2.
3. В фиксированном порядке executor, machine, libraries, registry, journal, bindings: u64 big-endian длины ASCII-имени домена, байты имени; u64 big-endian длины payload, байты payload.
4. Результат `sha256:` + lowercase hex SHA-256 всех байтов framing.

Не применяется предварительный digest компонента; длина — bytes, не символы. Не допускается trailing content, иной порядок доменов или неканонический JSON payload. Artifact/1 не равен artifact/2 и доступен лишь explicit legacy API.

Фиксированный encoder-вектор (не валидная машина; проверяет только framing): executor=`alula-probe`, machine=`{}`, libraries=`[]`, registry/journal пустые, bindings=`{"bindings":[],"bindings_version":1}`. Длина 213 bytes; hex:

```
616c756c612d6172746966616374000000000200000000000000086578656375746f72000000000000000b616c756c612d70726f626500000000000000076d616368696e6500000000000000027b7d00000000000000096c696272617269657300000000000000025b5d00000000000000087265676973747279000000000000000000000000000000076a6f75726e616c0000000000000000000000000000000862696e64696e677300000000000000247b2262696e64696e6773223a5b5d2c2262696e64696e67735f76657273696f6e223a317d
```

SHA-256: `sha256:5cafe8510510b2628fff4aa7dd0923a89eb84c0b7e6124f7355f0086bace0df0`. Перед приёмкой добавляются независимые vectors валидной машины, unicode/пустых компонентов, изменённой binding и ротации значения под прежним secret_ref. Artifact не удостоверяет конкретное значение секрета — это явная граница доказательства.

## E. Долговечный service-call/2

CallKey ровно `{instance_id,request_id}`: первый неизменен при restart и новый для нового экземпляра. Fingerprint — SHA-256 однозначной рамки домена service-call/2, CallKey, канонических typed input bytes и binding identity. Повтор исходного ключа требует тот же fingerprint, иначе конфликт без изменения исхода.

Состояния хранилища: Queued, Dispatching, AwaitingResponse, OutcomeReady, EffectUnknown, Resolved, Acked. Ветка CancelledBeforeSend возможна только с доказательством, что транспорт не приступил к отправке; закрытие ожидания — отдельный флаг, не доказательство отката. Все переходы атомарны и crash-durable; network начинается только после commit Queued и Dispatching. Исход/receipt сохраняются до подтверждения вызывающему.

| Состояние | Событие | Следующее состояние / действие |
|---|---|---|
| нет записи | enqueue, разрешённый контракт/binding | Queued, durable receipt, затем worker |
| любое | тот же ключ+fingerprint | вернуть ту же запись/исход, не новый эффект |
| любое | конфликт fingerprint | отказ, исход не затирать |
| Queued | cancel до захвата worker | CancelledBeforeSend, transport не запускается |
| Queued | worker claim | Dispatching, durable commit перед I/O |
| Dispatching/AwaitingResponse | доказанный окончательный ответ | OutcomeReady, сохранить protected raw response и typed outcome |
| Dispatching/AwaitingResponse | crash/timeout/cancel после возможной отправки | EffectUnknown, блокировать эффект; stop I/O; поздний ответ только evidence |
| Queued после restart | не было claim | восстановить очередь без потери |
| Dispatching/AwaitingResponse после restart | нет доказанной удалённой идемпотентности/сверки | EffectUnknown, сеть не повторять |
| OutcomeReady после restart | receive | повторно выдать исход до durable ack |
| EffectUnknown | авторизованный resolution commit | Resolved, durable receipt и effect_resolved для движка |
| OutcomeReady/Resolved | ack после engine commit | Acked, tombstone/fingerprint сохранить |

Локальный dedup не доказывает exactly-once удалённого POST. Retry mode=`never` — default. Mode=`remote_idempotency` допустим только с закреплённым operation_id, evidence_ref и mapping удалённого ключа из CallKey; replay тот же remote key, никогда новый. Без подтверждённой идемпотентности рискованный повтор — отдельное resolution решение, не политика «retry по 5xx».

Тombstone сохраняется всё время существования экземпляра и его поддержанных replay-идентичностей. GC деталей по retention не удаляет ключ/fingerprint/статус. После окончательной архивации экземпляра persistent fence отвергает все поздние ключи этого instance_id; удаление исхода никогда не открывает право повторить эффект. Срок replay и архивирование объявлены в host lifecycle configuration и проверяются при startup. Истечение TTL не становится новым вызовом.

## Движок, EffectUnknown и авторизованное разрешение

Отдельный вариант входного протокола `effect_unknown {call_key,fingerprint,reason}`. Reason — закрытый безопасный код (например send_outcome_unconfirmed, restart_during_dispatch, response_not_committed), не произвольное exception text. Это не request.failure/timeout/connection_lost/no_result. Движок атомарно фиксирует unresolved и suspended; pending new sends для этой машины не выдаются. Если механизм не поддержан — durable fail-closed остановка, не ignored event. Restart сохраняет suspended/unresolved.

Resolution API принадлежит хозяину и авторизованному principal, не HTTP-provider. Запрос содержит resolution_id, call_key, fingerprint, actor, authority, disposition, evidence_ref, decision_ref. Authorization проверяет policy хозяина до commit; доверие не определяется строкой actor из callback. Подтверждение API — durable receipt после CAS EffectUnknown→Resolved; одновременно активное разрешение одно. Тот же resolution_id+payload идемпотентен, конфликт/чужой ключ — отказ без overwrite. Гонка позднего ответа и resolver разрешается тем же CAS; поздний ответ не resume, только защищённое evidence.

Dispositions:

- confirmed_result: typed outcome + evidence_ref, ledger исходного вызова разрешается без network replay. Только при expectation=Open и suspended original appeal допустим apply_original_outcome с прежним request_id; при expectation=Closed — только resolve_closed_effect_only, без перехода старого обращения.
- proven_not_effected: evidence_ref доказывает отсутствие эффекта; старый UNKNOWN остаётся в истории. При expectation=Open разрешён explicit retry_original_appeal с новым request_id, не replay старого ключа; при Closed — только resolve_closed_effect_only.
- authorized_risk_retry: decision_ref/evidence_ref и отдельное полномочие risk_retry. При expectation=Open возможна отдельная новая попытка retry_original_appeal; при Closed — только ledger resolution. Новый эффект после Closed требует новой авторизованной операции через действующий маршрут, не оживления отменённого обращения. Не generic human_continue и не изменение UNKNOWN на «успех».

Компенсация — отдельная операция со своим ключом/outcome и возможным UNKNOWN, не ложный «rollback done». Resolution API явно несёт continuation enum: apply_original_outcome / retry_original_appeal / resolve_closed_effect_only, с допустимостью по disposition и durable expectation status выше; иных target-state строк из недоверенного callback нет. Cancel и timeout атомарно закрывают expectation окончательно; поздний resolution не может его открыть. Движок проверяет continuation, expectation generation и suspended original appeal перед применением. При закрытом ожидании машина остаётся в сохраняемой uncertainty-stop, пока отдельное авторизованное действие хозяина не завершит её или не выполнит заранее объявленный маршрут; это не обычный timeout failure.

`effect_resolved {call_key,fingerprint,resolution_id,disposition,evidence_ref}` повторно доставляется до durable ack. Typed outcome confirmed_result остаётся в защищённом payload канале, не открытом журнале. Сначала движок сохраняет проверенное принятие/выбранный переход, затем ack; restart между ними повторно ack, не повторный переход/эффект.

## HTTP/HTTPS и ownership библиотечных gaps

Приоритет зависимостей: native nova-http/nova-tls. Проверенные имена публичных типов — `http.Request` и `http.Response` (nova-http/src/message.nv), оба consume с must-consume Body; Alula их не дублирует типами HttpRequest/HttpResponse. Адаптер формирует Request из типизированного входа; status/headers копируются из Response до потребления body, а body читается с транспортными лимитами. Конкретные release pins фиксируются после проверки исправленных библиотек; локальные source/override не равны выпущенной зависимости. WinHTTP ABI-проба — только feasibility, не выбранный production backend.

На исследованных source nova-http real transport буферизует до EOF, подавляет read errors и использует unchecked UTF-8; публичная конфигурация пока не доказывает bounds/cancel/framing. Это внешний gap, не маскируется Alula wrapper. Исправления соседних репозиториев требуют отдельного разрешения владельца и independent acceptance; пока Alula может реализовать parser/контракт/protocol/store, но objective НЕ завершена до HTTP/TLS AC.

Execution queue bounded; durable send admission и worker scheduling не смешиваются. Backend прерывает DNS/connect/handshake/write/read по absolute deadline/CancelToken, учитывает late callbacks; shutdown дожидается освобождения ресурсов, не оставляет фибры/handles. Bytes декодируются после корректного framing, UTF-8 boundary не зависит от TCP chunks. Проверка TLS chain/hostname обязательна; endpoint/method/header validation до сети; response limits применяются во время приёма и decompression, не post-hoc.

## F. Виды и типы

Один описатель вида управляет parsing/checking/dispatch/answer decoding и допустимыми lifecycle свойствами. Не допускается независимый список service в иных матчах. Progress/parts — одна семантика; воротные form returns=false, включая explicit 0; free_input — самостоятельный input-only wire, без ворот/ответа. Invariants descriptor проверяются на всех видах, не только на service.

D2: "text"/"float" в литеральном наборе — данные; text/float вне кавычек в типе 0.33 — ошибка. Парсер отвечает за distinction, не фильтр JSON keys. Мигратор обходит реальные позиции типа/сигнатуры, включая decoder expressions, не любые поля с именем type/result; строковые payload и имена не переписываются.

## Миграция и приёмка (обязательные deliverables)

- Legacy registry v1→v2: общий parser/encoder, сохранены 72 объявления методики, 13 универсальных, named type sets, ограничения и все metadata; потери/неоднозначность дают места+ненулевой exit, не silent downgrade. Методика запускает мигратор сама; fixtures вручную не правим. Прежний план копии 13 строк text→str отменён.
- Explicit миграторы Alula 0.32→0.33, binding draft→bundle v1 с местами требуемых adapter/authority настроек; artifact/1 не изображается совместимым с artifact/2; storage protocol versions проверяются до startup.
- Машина/реестр принимают все общие grammar fixtures с одинаковым AST и diagnostics; quoted D2/strict word red→green; missing/duplicate/unknown metadata red.
- Freeze/type conflict, slot duplicate/missing/unauthorized/несовместимая binding: red до network. Binding mutation меняет artifact; secret value rotation нет; logs/storage/artifact leak tests.
- Fault injection во всех окнах: до enqueue commit; после enqueue перед network; после возможного send; после response перед save; после save перед receive; после engine save перед ack; после ack; restart каждого окна. Не потерян исход/receipt, не повторён неизвестный эффект; честный UNKNOWN.
- Два instance с одинаковым request_id изолированы; fingerprint conflict; tombstone/replay after retention; closed instance fences; unknown сохраняется, блокирует новые эффекты, не нормализуется; resolution authority/duplicate/conflict/CAS/late response/restart.
- Активное I/O реально прекращается deadline/cancel, гонки callback/cleanup доказаны; late outcome не возобновляет закрытое ожидание.
- HTTP/HTTPS: split UTF-8, chunked, content length, premature EOF/read failure, keepalive, informational/bodyless responses, bytes/decompression limits, DNS/connect/handshake/read/write stall; valid/invalid chain/hostname; redirect/auth isolation, TLS downgrade refusal; mapping 4xx/5xx и несовместимого ответа.
- Полный пакетный набор, примеры, guards, migrator selftests/idempotency и independent acceptance на exact SHA. Старые зелёные unit counts не переносятся на новую готовность.

## Уточнения exact формы F1–F5 (2026-11-22)

### F1. Canonical JSON и проверка source

Единый encoder соответствует JSON-профилю контракта значений: UTF-8 без BOM, whitespace и Unicode normalization; object keys сортируются по Unicode code point; массивы сохраняют порядок, кроме явного canonical sorting bindings по service_id и libraries по name. Strings: `"` и backslash экранируются, короткие escapes для backspace/tab/LF/formfeed/CR, другие U+0000–001F — lowercase `\u00xx`; slash и остальные Unicode scalar values записываются буквально. Invalid UTF-8, unpaired surrogate и duplicate keys отвергаются декодером. Разбор документа допускает форматирующий whitespace; trailing non-whitespace bytes отвергаются. Encoder output не имеет trailing LF/bytes.

Integers — canonical decimal без leading zeros и `+`; binding числовые административные параметры целые, диапазоны ниже. Finite f64 в machine/config — правила shortest-roundtrip профиля codec: nearest-then-even, fixed notation при -6 <= decimal exponent <= 20, иначе lowercase e без leading zero exponent; отрицательный ноль сохраняется как -0.0, положительный f64 zero как 0.0. Nonfinite — точный `$float`-tag профиля codec (NaN/Infinity/-Infinity), допустимый только schema-supported f64; нельзя создавать произвольные теги или сериализовать bare NaN. Типизированный decoder сохраняет f64/int distinction согласно AST; config canonicalizer получает schema адаптера, а не угадывает тип по JSON lexical spelling. Binding policy parameters никогда не допускают f64/nonfinite. Канонический machine/config encoder и typed input codec используют один нормативный профиль, не json.dumps в качестве реализации.

Executor payload — canonical JSON `{name:"alula",version:"0.33.0",implementation_digest:"sha256:…"}`: digest закреплённой реализации исполнителя, не произвольное display name. Source validator проверяет declared library hash по содержимому и нормативному definitions_hash алгоритму языка до включения в frame; имя/hash без соответствующих content bytes не принимаются как доказательство. Registry/journal UTF-8 source bytes остаются byte-sensitive. Framing проверяет размер каждой компоненты, сумму длин и u64 overflow до allocation; configurable source cap применяется до построения общего буфера. SHA-256 считается потоково по domains/bytes.

Дополнительный encoder-only vector: machine payload UTF-8 `{"config":{"ratio":0.125},"escaped":"\"\\n","unicode":"эхо"}`, прочие компоненты как исходный ASCII vector. Это f64/config/quote/backslash/Unicode vector, не валидная машина. Frame hex:

```
616c756c612d6172746966616374000000000200000000000000086578656375746f72000000000000000b616c756c612d70726f626500000000000000076d616368696e65000000000000003f7b22636f6e666967223a7b22726174696f223a302e3132357d2c2265736361706564223a225c225c5c6e222c22756e69636f6465223a22d18dd185d0be227d00000000000000096c696272617269657300000000000000025b5d00000000000000087265676973747279000000000000000000000000000000076a6f75726e616c0000000000000000000000000000000862696e64696e677300000000000000247b2262696e64696e6773223a5b5d2c2262696e64696e67735f76657273696f6e223a317d
```

Digest `sha256:98c4766bc13b87980aad7d1e5e73c0caf3d651acf06104e74bb96bcc494c40c4`; hex — первоисточник escaping ожидаемых bytes, не рендер prose.

### F2. Closed binding values, clocks и authority

- provider_kind: только `http` для первой production-привязки (service-contract не зависит от этого enum).
- retry_policy.mode: `never` / `remote_idempotency`; never требует evidence_ref=operation_id=null. Remote требует непустые evidence_ref/operation_id и зарегистрированное доказательство remote scope, retention, stable identical payload/key и result recovery.
- tls.trust: `system_roots` / `custom_roots`; system_roots требует trust_ref=null, custom_roots требует nonempty trust_ref с digest trust material. client_identity_ref=null либо разрешённая ссылка на mTLS-identity. Insecure mode отсутствует. Trusted root store version/fingerprint фиксируется в выбранном bundle при startup, изменение набора требует новой binding identity.
- proxy.mode: `none` / `http` / `https`; none требует endpoint=secret_ref=null; http/https требуют URL соответствующей схемы, secret_ref=null либо разрешённая ссылка. Ambient proxy/auth отсутствуют.
- Все nullable keys ОБЯЗАТЕЛЬНЫ в JSON, отсутствие key не равно null. Mapping.version — integer 1..2147483647; implementation_digest — `sha256:`+64 lowercase hex; mapping.config — strict schema адаптера, до сети отвергаются неизвестные поля, несовместимые значения и превышенные bounds. Schema digest и version входят в adapter identity. Максимальный canonical config — 1 MiB.
- timeout connect_ms/total_ms: 1..2147483647; total включает очередь. На durable enqueue сохраняются admitted_at_utc_ms и expires_at_utc_ms с checked addition. Restart не обновляет expires_at. Во время жизни процесса monotonic budget ограничивает elapsed time; после restart remaining=max(0,expires_at-current_utc). Откат UTC ниже durable time high-water — fail-closed clock_fault, не продление срока. Истёкшая queue запись не запускается.
- limits header_bytes: 1..1048576; encoded/decoded_body_bytes: 1..1073741824; действующий deployment cap может быть ниже, тогда отказ startup/admission, не silent clamp. redirects.max_hops: 0..20, integer; при 0 allowed_origins пуст. Все counts строго целые.
- URL: абсолютный http/https URL без userinfo, fragment, CR/LF/NUL; валидные host/port; port 1..65535. Unicode host нормализуется IDNA-профилем backend с закреплённой version, регистр host folded; IP normal form; effective port 80/443 при отсутствии. Origin сравнивается как `(lowercase scheme, canonical host, effective port)`; DNS endpoint не равен IP endpoint автоматически. Paths/query не участвуют в origin equality. Request mapping не может выйти за approved origin/path scope; итоговый URL повторно проверяется authority до I/O.
- Method — case-sensitive HTTP token, только явно разрешённые endpoint policy methods; CR/LF/SP и non-ASCII запрещены. Headers — RFC token names и field-values без CR/LF/NUL; сравнение duplicate names ASCII case-insensitive. Bundle запрещает duplicates header name вообще (однозначный безопасный subset конфигурации; HTTP Response HeaderMap сохраняет все повторные строки, включая Set-Cookie). Не coalesce duplicate headers. Headers и secret_refs не пересекаются по header name; несколько refs на одно имя запрещены. Host/Content-Length/Transfer-Encoding задаёт transport; их ручные overrides запрещены.

Canonical binding identity = `sha256:`+SHA-256 рамки ASCII `alula-service-binding`+00, u32BE 1, u64BE длины canonical JSON отдельной binding и сами bytes. Secret values никогда не участвуют. Схема и версия mapping.config являются частью bytes binding через adapter declaration.

### F3/F4. Expectations, доставка и полные переходы

Expectation enum `Open` / `Closed`; closure_reason `cancelled` / `deadline` / `completed`. Cancel/deadline устанавливают Closed атомарно с generation increment; Closed необратим. Uncertainty без cancel/deadline сохраняет Open, но suspended. Continuation проверяется по durable expectation generation и suspended original appeal, не только CallKey.

| Ветка | Точный исход |
|---|---|
| Dispatching, подтверждена отправка | AwaitingResponse; durable sent marker |
| Dispatching, доказано отсутствие отправки и transport failure | OutcomeReady с определённым transport failure, receive/ack обычные; retry только с новой попыткой по explicit policy |
| Queued, deadline/cancel до claim | CancelledBeforeSend+Closed; durable delivery generation для cancelled receipt; ack сохраняет tombstone |
| Dispatching/AwaitingResponse, ответ при Open | OutcomeReady; transport result сохранён; доставка после engine commit завершается Acked |
| Dispatching/AwaitingResponse, ответ при Closed | raw result/evidence сохранены; uncertainty ledger resolve через authorized resolution, старое ожидание не resume |
| OutcomeReady, cancel конкурирует с engine acceptance | CAS на expectation generation: acceptance первым → Completed/Acked, cancel terminal receipt already_completed; cancel первым → Closed, OutcomeReady сохраняет известный outcome, выдаёт отдельный cancelled_known_outcome receipt, engine фиксирует закрытие без применения старого ответа, затем durable ack → Acked; stale acceptance отказ, UNKNOWN не создаётся |
| EffectUnknown, cancel/deadline | Closed, unknown сохраняется, stop transport идемпотентен; UNKNOWN event остаётся отдельной доставкой |
| Resolved, cancel до engine acceptance | Closed; continuation деградирует только до resolve_closed_effect_only через новый generation/receipt; stale continuation отвергается, не тихая замена принятого решения |
| Resolved, cancel после accepted continuation | вернуть receipt already_resolved/applied, не отменять уже выбранный переход задним числом |
| Acked, cancel | terminal receipt already_completed/closed, no network/no rewrite |
| Acked replay, details сохранены | вернуть terminal receipt/outcome по policy, no network |
| Acked replay, details удалены | точный terminal receipt outcome_expired с key/fingerprint/status; no network |
| несуществующий key, cancel/ack/resolution | rejected unknown_call, не создать запись/эффект |
| invalid transition или event generation | rejected invalid_state/stale_generation, без изменения исхода |

UNKNOWN и RESOLVED имеют разные durable delivery IDs `(CallKey,event_kind,generation)`. Ack принимает delivery_id и fingerprint, не общий request_id. Поздний ack UNKNOWN подтверждает только фиксацию suspended/unresolved в движке, не поглощает последующий RESOLVED. Tombstone call outcome и delivery ack ledger отдельны. Receive не удаляет событие; при выдаче оно остаётся outstanding до durable ack. Повтор после restart использует те же IDs.

Suspension действует на весь instance: новые worker claims запрещены под тем же instance fence/CAS, queued записи остаются сохраняемыми, active calls реально останавливаются согласно policy; возможные эффекты других inflight становятся отдельными UNKNOWN, а готовые outcomes сохраняются. Новый network не начинается после suspended marker; race claim/suspend разрешается atomic instance permit до отправки. Resume допустим лишь после разрешения всех unresolved effects и explicit continuation decision. Не смешивать suspended ledger с конкретным machine state name.

До удаления деталей instance fence создаётся атомарно и durable; startup отказывает reopen архивированного instance_id. Нельзя сначала удалить tombstones, затем написать fence. Protected evidence UNKNOWN не удаляется до resolution; retention expiry требует archival/evidence preservation, а не разрешение replay. После resolution raw details можно GC по policy, но key/fingerprint/fence и resolution receipts остаются.

Обязательные AC добавлены: cancel+confirmed_result → ledger-only; cancel+risk_retry → запрет retry_original_appeal; timeout+late result → ledger-only; resolver/cancel CAS обе очередности; cancel OutcomeReady/Resolved/Acked; UNKNOWN ack после RESOLVED не удаляет новое событие; suspended instance с двумя сервисными вызовами; replay после details GC → outcome_expired без сети; instance fence before GC.

### F5. Exact call fingerprint и remote key

Fingerprint frame: ASCII `alula-service-call`+00, u32BE 2; domains в порядке instance_id,request_id,input,binding. Каждый domain: u64BE name length/name bytes, u64BE payload length/payload bytes. IDs UTF-8 scalar strings, input — schema-aware typed canonical bytes по контракту значений (включая nominal names/constraints), binding — ASCII полной canonical binding identity. Result `sha256:`+lowercase SHA-256 frame. Никакой plain JSON input fingerprint и concatenation без lengths. Byte caps/overflow проверяются до allocation.

Remote idempotency key — `alula-call/2:`+hex SHA-256 рамки ASCII `alula-remote-call`+00, u32BE 2, затем domains instance_id,request_id в таком же length framing. Это не request_id сам по себе; replay stable, новая попытка/new instance дают новый ключ. Remote replay разрешён только пока доказанная retention удалённого key/result покрывает durable call age; вне окна UNKNOWN до сверки, не новый key и не слепой retry.

Фиксированный fingerprint vector (codec component fixture, не полный service input record): instance_id=`instance-A`, request_id=`address-1`, schema `{"int_min":"0"}`, value 4, binding=`sha256:`+64 нуля. Typed input hex `4a000000000000000f7b22696e745f6d696e223a2230227d0000000000000004`. Frame hex:

```
616c756c612d736572766963652d63616c6c0000000002000000000000000b696e7374616e63655f6964000000000000000a696e7374616e63652d41000000000000000a726571756573745f69640000000000000009616464726573732d310000000000000005696e70757400000000000000204a000000000000000f7b22696e745f6d696e223a2230227d0000000000000004000000000000000762696e64696e6700000000000000477368613235363a30303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030
```

Expected `sha256:c4e96d891d8f85a828626e0da43c9b116804d0de7dbd8be0652366d973da0344`. Binding zeros намеренно synthetic; валидатор startup не принимает его как доказательство существующего adapter/provider. Добавляются record nominal-type/constraint-change vectors и remote-key scopes до acceptance реализации.

### Exact-дельта полей identity и known cancelled outcome

Mapping.schema_digest — обязательное `sha256:`+64 lowercase hex canonical schema адаптера; engine/host проверяют совпадение с зарегистрированным adapter schema до network. Это отдельное поле strict JSON, не неявное свойство implementation_digest. TLS.trust_material_digest — обязательный digest выбранного публичного trust material (нормативный canonical список DER root cert bytes, сортировка по cert SHA-256, length-prefixed, без private keys). Для system_roots bundle фиксирует snapshot выбранных системных roots и digest; trust_ref=null. Для custom_roots trust_ref непустой, digest обязателен и сверяется с разрешённым material. Trust material change требует нового bundle/artifact; private key/secret rotation не входит в identity. Неизвестное поле/отсутствующий digest/wrong registered digest — startup отказ.

Cancelled known outcome: если definitive raw/typed outcome уже durable, отмена/истечение срока закрывает ожидание, но НЕ создаёт EffectUnknown. После CAS создаётся отдельная delivery generation `expectation_closed` с reason cancelled/deadline и receipt `cancelled_known_outcome`/`deadline_known_outcome`, ссылка на защищённый known outcome. Движок сохраняет закрытие ожидания и его receipt без применения прежнего ответного перехода, ack подтверждает эту delivery → Acked; эффект известен, resolution API ему не нужен. Outstanding более ранняя answer delivery помечается superseded durable: stale ack подтверждает только свой delivery id, не новый closure receipt; повторный receive выдаёт closure до ack. После restart закрытый known outcome не превращается в UNKNOWN и не replayed. Late definitive response после cancelled UNKNOWN остаётся evidence для авторизованного resolution, не этой автоматической ветвью. Оба пути различаются по наличию durable definitive outcome до cancel CAS.

При cancel в Resolved, где эффект уже определён подтверждённым исходом, closure использует тот же known-outcome путь и отдельный receipt; новая resolution для определённого эффекта не нужна. При Resolved с разрешением рискованного повтора и ещё не принятой continuation — continuation отвергается по Closed generation, ledger сохраняет решение; новый вызов только новой авторизованной операцией. AC: known outcome + cancel/deadline + restart + ack обе очередности; stale answer ack не глотает closure; UNKNOWN не появляется на known ветви.

## Пин и согласование

Эта карточка — конкретизация полного вердикта методики A–F от 2026-11-22. На отдельную сверку отправляются: artifact/2 bytes и vector, bundle serialization/config authority, transitions/EffectUnknown/resolution API, retention fence. Пакетный runtime ещё не изменён по этому дизайну. После подтверждения exact SHA — реализация; публикация только отдельным словом владельца.
