# Alula 0.37 · Service adapters / Сервисные адаптеры

Run these commands from the repository root on Linux with the release CLI, Python 3 and OpenSSL.
The fixtures create temporary operator directories and use local receivers only.

```sh
cli="$PWD/target/alula"
"$cli" check examples/gitlab/pipeline.alula.md --registry examples/gitlab/registry.md
python3 -I probes/service037/proof.py "$cli"
python3 -EsB probes/service037/https_test.py "$cli"
python3 -EsB probes/service037/crash.py "$cli"
```

[Machine](gitlab.alula.md) · [Registry](registry.md) · [Operator setup](proof.py) ·
[TLS](../https_probe/README.md) · [Offline OpenAPI generator](../openapi037/README.md)

## Как связаны машина, адаптер и адрес

В реестре `gitlab` принимает `GitLabRequest` и возвращает `GitLabResult`.
В состоянии обращения можно передать значение из входа, как в этой машине,
или написать выражение напрямую, как в [примере](../../examples/gitlab/pipeline.alula.md).

```md
- Party: gitlab
- Request: GitLabRequest.PipelineStatus { project: 42, pipeline: 123 }
```

Адаптер выбирает операцию по варианту PipelineStatus. Он строит путь из отдельных сегментов
и помещает project и pipeline в соответствующие позиции. Получается GET
`/api/v4/projects/42/pipelines/123`. Адрес сервера и ключ задаёт оператор.
Для CreateIssue применяется POST, для CloseIssue применяется PUT. Проверка структуры
запроса и результата выполняется до работы с транспортом.

В [proof.py](proof.py) функция check создаёт полный комплект. Например, для native
файл `pipeline-status/grant.json` содержит `{"project":42,"pipeline":123,"status":"success"}`.
В `binding.json` перечислены все три операции. Для каждой задаются идентификаторы операции
и маршрута, транспорт, разрешённые проекты и SHA-256 точных байтов её grant.json.
Пустой список проектов запрещает операцию. Отпечаток адаптера берётся из байтов
[src/service_adapters/gitlab.nv](../../src/service_adapters/gitlab.nv) той же сборки.
В executor.toml указывают абсолютный каталог оператора и SHA-256 точных байтов binding.json.

```toml
service_gitlab = ["/srv/alula/operator", "<sha256 binding.json>"]
```

Из приватного каталога экземпляра с input.json и executor.toml выполните следующие команды.
Задайте ALULA и EXAMPLE абсолютными путями к CLI и probes/service037.

```sh
"$ALULA" prepare "$EXAMPLE/gitlab.alula.md" --id sample --registry "$EXAMPLE/registry.md" --config executor.toml --input input.json
"$ALULA" resume sample
```

Пример input.json для этого вызова

```json
{"request":{"$variant":"GitLabRequest","name":"PipelineStatus","fields":{"project":42,"pipeline":123}}}
```

## Границы исполнения

* `native` читает закреплённый снимок статуса. `mock` сверяет отпечаток запроса и отдаёт ответ из допуска.
* `process` сверяет программу, каталог и аргументы с допуском. Дочерняя программа выдаёт JSON в stdout.
* `http` использует прямое HTTPS-соединение с закреплённым IPv4 и проверкой имени сервера.
  Для системного доверия ca_sha256 оставляют пустым. Для частного центра кладут ca.pem рядом с grant.json
  и закрепляют SHA-256. credential_ref выбирает файл <code>имя.token</code> в том же каталоге.
  Пустое значение означает анонимный запрос. Перенаправления и сжатие отключены.
* В штатный CLI встроен gitlab-stand. Для другого контракта зарегистрируйте адаптер в хосте Nova.
  Генератор OpenAPI создаёт исходники кодеков для поддерживаемого подмножества схем.
  Регистрацию, полномочия и сборку выполняет владелец хоста.

## Recovery / Восстановление

Keep the operator directory writable only by trusted operators. The machine and child process must
not be able to publish receipts. Use separate OS permissions where necessary. A receipt is trusted
local evidence, not a remote signature. Use unique instance IDs within each operator namespace.

При потере ответа исполнитель оставляет исход Unknown (код 3). Повторный resume не отправляет
запрос заново. Доверенный сверяющий процесс может подтвердить исход по независимым данным сервера
и атомарно опубликовать файл receipts/KEY.json в каталоге оператора. Точную формулу ключа и восемь
полей квитанции показывает ветка lost в [proof.py](proof.py). Исполнитель сверяет экземпляр,
запрос, артефакт, отпечаток входа, операцию, идентификатор квитанции, статус и тип ответа.
При отсутствии доказательств исход остаётся неизвестным. Автоматического опроса GitLab нет.
В [crash.py](crash.py) сервер записывает задачу до остановки CLI. Два конкурирующих resume
и последующее восстановление должны оставить ровно один POST и одну задачу.
