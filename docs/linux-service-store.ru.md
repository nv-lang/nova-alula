# Журнал вызовов сервисов в Linux

[English](linux-service-store.md)

Доверенный хост запускает Python по абсолютному пути с параметрами `-I -u` и абсолютным путём к `tools/service_call_backend.py`. Оба вспомогательных модуля должны лежать рядом. В Ubuntu установите `python3-cryptography` для системного интерпретатора или `cryptography` в выбранном виртуальном окружении. Проверьте импорт тем же интерпретатором, например `/usr/bin/python3 -I -c 'from cryptography.hazmat.primitives.ciphers.aead import AESGCM'`.

## Однократная подготовка

Создайте отдельные закрытые каталоги для ключей и данных от имени учётной записи сервиса. Контролируйте права на родительские каталоги. Команда завершится ошибкой, если файл ключа уже существует.

```sh
umask 077
mkdir -p "$HOME/.alula/keys" "$HOME/.alula/data"
python3 - "$HOME/.alula/keys/service.key" <<'PY'
import os, sys
with open(sys.argv[1], 'xb') as f:
    f.write(os.urandom(32))
    f.flush()
    os.fsync(f.fileno())
PY
```

Каждому журналу нужен собственный случайный двоичный ключ длиной 32 байта. Обычный файл должен принадлежать эффективному пользователю процесса, иметь права 0400 или 0600 и одну жёсткую ссылку. Последний компонент пути не может быть символьной ссылкой. Храните защищённую резервную копию отдельно. При перезапуске используйте тот же ключ. Автоматической ротации и восстановления утраченного ключа нет. Доступ к ключу и журналу позволяет прочитать закрытые данные.

## Открытие

Добавьте поле в объект `open` версии 2 в `StoreProcessConfig.initialization`. Укажите абсолютный путь к ключу, а в существующем поле `path` — абсолютный путь к журналу в каталоге данных. Сохраните параметры разрешений, часов и срока хранения. Кадр формирует только доверенный хост. Байты ключа нельзя передавать в кадрах, аргументах команды или логах.

```json
{"protection":{"provider":"linux-aesgcm","key_path":"/home/service/.alula/keys/service.key"}}
```

В Windows используйте `{"protection":{"provider":"windows-dpapi"}}`. Только Windows принимает и прежний кадр v2 без этого поля, выбирая пользовательский DPAPI. Если в Linux отсутствует провайдер или зависимость, ключ некорректен либо проверка подлинности журнала не прошла, хост получает `backend_open_failed`. Остановитесь и проверьте настройки. Не обнуляйте журнал. Режима открытого хранения нет.

В Linux HKDF-SHA256 с доменом `alula-service-call/2/linux-aesgcm/v1` выводит отдельные ключи AES-256-GCM и HMAC-SHA256. Для закрытых данных используются свежий случайный nonce длиной 12 байт, связанные данные хранилища и тег длиной 16 байт. Административные метаданные видны. Завершающие 32 байта удостоверяют каждый полный кадр вместе с заголовком, в том числе после уплотнения. Windows сохраняет прежний SHA-256. Журналы разных провайдеров невзаимозаменяемы.

При восстановлении незавершённая последняя запись отбрасывается. Проверка подлинности кадров не предотвращает удаление, усечение или откат к старой корректной копии. Защитите каталог и резервные копии.

## Адресная проверка

Загрузите окружение Nova и запустите из корня репозитория. Тесты создают временный каталог, одноразовые ключи и локальные дочерние процессы.

```sh
set -eu
umask 077
export ALULA_STORE_TEST_DIRECTORY="$(mktemp -d)"
export ALULA_STORE_TEST_PYTHON=/usr/bin/python3
export ALULA_STORE_TEST_BACKEND="$PWD/tools/service_call_backend.py"
export ALULA_STORE_TEST_KEY_PATH="$ALULA_STORE_TEST_DIRECTORY/key"
head -c 32 /dev/urandom > "$ALULA_STORE_TEST_KEY_PATH"
export ALULA_STORE_TEST_PROBE="$ALULA_STORE_TEST_DIRECTORY/probe"
(cd probes/service_bridge_probe && nova build main.nv -o "$ALULA_STORE_TEST_PROBE")
nova test src/service_calls --jobs 2 --timeout 600
(cd tools && "$ALULA_STORE_TEST_PYTHON" -m unittest test_service_call_store)
```
