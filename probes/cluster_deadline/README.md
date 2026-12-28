# Гонка срока и ответа в локальном Cluster

Запуск из корня Алулы на Linux с Oracle 0.1.19 и окружением
[совместной проверки](../cluster_contract/README.md). Понадобятся Python 3,
Bash, jq, Git, clang, nova-heavy-slot и локальный кэш зависимостей.

```sh
parent=$(mktemp -d)
bash probes/cluster_deadline/proof.sh "$parent/evidence"
cat "$parent/evidence/status.tsv"
```

Сценарий проверяет SHA256 архива Cluster `2bf0095a` и CLI Алулы `8ad4c72a`,
затем в одноразовой копии применяется [патч для 0.37](../cluster_contract/release-037.patch).
В каталог доказательств попадают входы, команды, коды возврата, журналы и профили.
Существующий каталог не перезаписывается. Проверка не запускает рабочие службы.

| Сценарий | Что должно произойти |
|---|---|
| Срок 100, сигнал 99 | Running и адрес сохраняются. Новая запись с квитанцией applied/unchanged допустима. |
| Сигнал 100 первым | Expiring. Поздний ответ по текущему адресу не даёт успеха. После settled итог TimedOut. |
| Ответ первым | Done. Поздний срок получает stale_wait. |
| Отмена первой | Cancelling. Ответ и срок по действующему адресу сохраняют состояние. После settled итог Revoked. |
| Дубль | Тот же вход возвращает прежнюю квитанцию. Изменённый вход с тем же ID конфликтует. |
| Новая ревизия | Старый план получает revision_conflict и не виден через lookup. |
| Смена владельца | Старые полномочия и commit отклонены. Адрес исходного ожидания сохранён. |

В каталоге профиля 16 записей переходов и два отдельных файла record для
профиля и машины. После закрытия адрес пустой. Новый сигнал получает stale_wait.

Проверка успешна только при итоговой строке `PASS local cluster deadline controls`.
Три отрицательные пробы ожидают ненулевые коды. Ошибочное ожидание Expiring на 99
даёт код 1. Две отдельные сборки с пропущенной проверкой адреса или поколения
владельца должны завершиться с кодом 101 на соответствующем утверждении.

**Граница доказательства.** В этом SDK значение срока сохраняет сама проба
в памяти. После переоткрытия профиля она передаёт время явно. Здесь не проверяются
SIGKILL с восстановлением срока из журнала Cluster, Raft, удалённая доставка
и автоматический распределённый планировщик. Для локального исполнителя Алулы
есть [отдельная проверка с SIGKILL](../../docs/timer-watch.ru.md).

<a id="restart"></a>
## Восстановление срока в Cluster 0fa28af64

Для этого прогона нужен другой архив. Его SHA256 равен
`ab49b33e70791a08558dfe4d4d7339cce25763a0c4bc0cc678005910b9a5b9de`.
Команды из корня Алулы для Linux, Oracle 0.1.19 и локального кэша зависимостей.
В `CLUSTER_INPUTS` находятся архив, патч и публичный CLI Алулы 0.37.0.
`KIT` указывает на каталог CallDeadline с JSON, манифестом и парой pins.

```bash
set -euo pipefail
export GIT_ALLOW_PROTOCOL=file
d=$(realpath "$CLUSTER_INPUTS")
w=$(mktemp -d)
archive="$d/cluster-0fa28af64bdef701d64c93a3bdd0433b2547fa87.tar"
echo "ab49b33e70791a08558dfe4d4d7339cce25763a0c4bc0cc678005910b9a5b9de  $archive" | sha256sum -c
tar xf "$archive" -C "$w"
(
  cd "$w"
  git init -q
  git apply --exclude=src/delivery.nv "$d/probe.patch"
  grep -Fx 'commit = "8ad4c72a7f687ff20f3e2cd907c7323e3bee72b1"' sdk/nova.lock.toml
  cp tests/runtime/held.nv sdk/src/runtime/
  cp tests/runtime/{signals,probe}.nv sdk/src/
  cd sdk
  nova-heavy-slot --targeted nova build --toolchain clang src/probe.nv -o "$w/timer"
)
python3 -I probes/cluster_deadline/restart.py "$w/timer" "$KIT" "$w/evidence"
```

Процесс A фиксирует открытие и срок. После первого SIGKILL процесс Б
восстанавливает индекс из журнала, отклоняет раннее событие и фиксирует
истечение. После второго SIGKILL процесс В повторяет событие и получает
прежнюю квитанцию без допуска. Контрольный экземпляр получает срок от
хозяина, первым фиксирует ответ и отклоняет запоздалый таймер.

Проверка читает четыре записи с диска и сверяет их контрольные суммы,
три поколения владельца и единственное событие таймера. Оба маркера
остаются за пределами профиля для сверки. Это проверка восстановления
локального SDK при явно переданном времени, без сетевого планировщика.

## Две смены лидера при остановке Parallel

Сценарий `leader.sh` использует тот же архив 0fa28af64 и готовый каталог
`BUILT_TARGET` с машинами, `cluster`, `node`, `judge`. В контрольном прогоне
на Selectel хост и узел взяты из комплекта 0.37, исходники src и raft/src
сверены с архивом. Judge собран из архива штатной Oracle 0.1.19.
Для запуска на Linux нужны отдельное пространство сети с одним интерфейсом
loopback и непривилегированный пользователь. Пример с правами только для
создания пространства и включения loopback:

```bash
out=$(mktemp -d)
sudo -n unshare -n bash -c '
  ip link set lo up &&
  exec setpriv --reuid="$1" --regid="$2" --init-groups --no-new-privs     env -i PATH=/usr/bin:/bin bash probes/cluster_deadline/leader.sh "$3" "$4" "$5"
' _ "$(id -u)" "$(id -g)" "$archive" "$BUILT_TARGET" "$out/run"
```

Сначала исполняется штатный тест. Во втором прогоне меняется только копия
теста. До предложения об истечении убивается лидер, проверяются прежняя
ревизия и байты открытия. После записи об истечении ответ теряется и лидер
снова меняется. Повтор возвращает прежнюю квитанцию. Обе дочерние отправки
отклонены. После уплотнения и перезапуска трёх реплик сохраняются квитанции
открытия, остановки и завершения. Журналы находятся в `baseline.log` и `double.log`.

В обоих прогонах тест явно предлагает истечение, указав срок 1 при открытии.
Здесь проверяется сохранность решения Raft. Пробуждение лидера по реальным
часам требует отдельного прогона.

## Automatic

Cluster `178cc51dca37c809d50cdd73a81b8a6f15156fae`, Linux, Oracle 0.1.19.
Use the archive of that commit, its built target (cluster, node and machines)
and the SDK probe built from tests/runtime/probe.nv with timer support.
For the Alula 0.37.0 comparison stage the SDK with the release patch excluding
src/delivery.nv, build the host, then build the probe against the same SDK.
Use absolute paths and fresh evidence directories.

```bash
python3 -I probes/cluster_deadline/restart.py "$probe" "$target/machines" "$out/auto" auto
python3 -I probes/cluster_deadline/restart.py "$probe" "$target/machines" "$out/late" overdue
sudo -n unshare -n bash -c 'ip link set lo up && exec setpriv --reuid="$1" --regid="$2" \
  --init-groups --no-new-privs env -i PATH=/usr/bin:/bin \
  bash probes/cluster_deadline/automatic.sh "$3" "$4" "$5"' \
  _ "$(id -u)" "$(id -g)" "$archive" "$target" "$out/raft"
```

The SDK cases kill the owner after opening and after firing. The overdue
case waits six seconds before restarting. The independent Parallel cases
exercise three local Raft processes with real clocks. They cover leader loss,
lost acknowledgement, two observers, cancellation and full group restart.
Compare the original receipt bytes and revision 2 after restart. The host
must launch watch per group. No remote clock skew or external effects tested.
