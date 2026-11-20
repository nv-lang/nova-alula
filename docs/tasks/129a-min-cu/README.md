# 129a: минимальный воспроизводящий тестовый юнит

Бисекция юнита `src/host_contract` пакета nova-alula до минимального состава (2026-11-20, Oracle 0.1.6).

## Как воспроизвести

1. Клон пакета (публичный 0.32.0 подходит) — заменить оба файла `src/host_contract/`:
   `contract.nv` и `contract_test.nv` — этими.
2. Oracle 0.1.6 (`nova 0.1.6`, архив SHA256 757acd9c65e4dde01a40ecd24e87e00bdb95849ded54a1cf6e80d5507e4055d4);
   `NOVA_CACHE=0`.
3. Команда: `nova test src/host_contract` — **красно**: CC-FAIL
   `src_host_contract_contract.c:107601:141: passing 'void *' to parameter of incompatible type 'nova_str'`.
4. A/B: заменить в `probe` прямой вызов на обход —
   `ro event = Incoming.incoming(ek, name, request, input); ro admit = submit_admission(h.engine, event, "p", "id", "fp")`
   (импорт `submit_admission`) — `nova test src/host_contract` **PASS**.
   `nova build src/alula.nv` к пробе не относится: модуль не входит в сборку программы
   (`src/alula.nv` его не импортирует) — зелёный билд здесь ничего не доказывает.
5. Флаги: `NOVA_MULTI_TU=0` — тот же `void*`; `NOVA_MULTI_TU=1` — другой сбой того же класса:
   `initializer element is not a compile-time constant` в part-файле.

## Состав

Два файла модуля `alula.host_contract` (~15 строк): `InstanceHandle` с одним полем
`engine Engine[AlulaMachine, AlulaState]` и `probe` с прямой формой; тест тривиальный.
Импорты: `alula.machine_run.{AlulaMachine, AlulaState}`, `alula.engine.{Incoming, EventKind, Journal, Store, Link, Time}`
(в A/B добавляется `submit_admission`).
