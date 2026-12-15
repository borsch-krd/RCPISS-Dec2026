# После закрытия

**Категория:** forensics · **Сложность:** medium

## Задание

В карточке заказа № 047 последней значится редакция 18. Мастер говорит, что вечером отправил исправленный документ, но архивист нашёл другую версию. После сбоя сохранились образ рабочего носителя и захват обмена. Установите, какая PDF-квитанция действительно закрепилась в архиве.

Ответ: `RCPISS{047_<operator>_<sha12>}`. `operator` — код оператора из принятой квитанции, строчными латинскими буквами; `sha12` — первые 12 шестнадцатеричных символов SHA-256 исходного PDF, без пересохранения.

**Файлы:** [forensics-medium.zip](files/forensics-medium.zip)

**Архив для деплоя:** [forensics.zip](files/forensics.zip).

## Решение

В архиве лежат `desk.img`, `uplink.pcapng` и условие в PDF. Начинаем с образа диска. Команды ниже рассчитаны на Linux или WSL и запускаются из папки с разбором. Нужны `mmls`, `fls`, `icat` из Sleuth Kit и `tshark`. Python-библиотеки устанавливаем в отдельное окружение:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install pycryptodome pypdf
unzip "files/forensics-medium.zip" -d evidence
mmls evidence/desk.img
fls -r -p -o 2048 evidence/desk.img
```

`mmls` показывает FAT16-раздел с началом на секторе 2048. Это смещение передаём в `fls`. Среди найденных файлов есть:

```text
r/r 517:     CLIENT/CLIENT.DB
r/r 519:     CLIENT/CLIENT.DB-WAL
r/r 521:     CLIENT/CLIENT.DB-SHM
r/r 522:     CLIENT/CLIENT.LOG
r/r 523:     CLIENT/LAUNCH.ENV
r/r 524:     CLIENT/CAPSULE.TXT
r/r * 581:   DIAG/_ESSION.KEY
```

Звёздочка означает удалённый файл. Его имя потеряло первый символ, но содержимое осталось в образе.

### Расшифровываем трафик

Извлекаем настройки, описание формата и удалённый файл:

```bash
mkdir -p disk
icat -o 2048 evidence/desk.img 523 > disk/launch.env
icat -o 2048 evidence/desk.img 524 > disk/capsule.txt
icat -r -o 2048 evidence/desk.img 581 > disk/session.keys
cat disk/launch.env
```

В `launch.env` указана переменная `SSLKEYLOGFILE`, которая ссылается на `SESSION.KEY`. В восстановленном файле лежат строки `CLIENT_HANDSHAKE_TRAFFIC_SECRET`, `SERVER_HANDSHAKE_TRAFFIC_SECRET`, `CLIENT_TRAFFIC_SECRET_0` и другие TLS-секреты. Это журнал ключей, который можно передать Wireshark для расшифровки соединения.

Открываем `uplink.pcapng`. В настройках протокола TLS указываем `disk/session.keys` в поле `(Pre)-Master-Secret log filename`. Для TCP-порта `18443` выбираем `Decode As → TLS`. После этого виден HTTP/2. То же самое через `tshark`:

```bash
tshark -r evidence/uplink.pcapng \
  -d tcp.port==18443,tls \
  -o "tls.keylog_file:$(pwd)/disk/session.keys" \
  -Y http2 -T pdml > http2.pdml
```

### Какая редакция сохранилась

В HTTP/2 несколько запросов идут по одному соединению. Разбираем их по `http2.streamid`:

| Поток | Содержимое |
|---|---|
| 1 | Отправка редакции 17 заказа 047, операция `K447-01` |
| 3 | Отправка редакции 18 заказа 047, операция `K447-02` |
| 5 | Другой заказ, 052 |
| 7 | Запрос `/v2/events?ticket=047&after=7310` |

Обе отправки заказа 047 получают `202` и `state=queued`. Это значит, что сервер поставил их в очередь. Результат обработки ищем в ответе на запрос событий из потока 7.

В нём JSON-записи идут по одной на строку. Сначала обе операции отмечены как `queued`, затем приходят два результата:

```json
{"seq":7313,"operation_id":"K447-01","ticket":"047","state":"persisted","object_id":"f7eb91dc-a206-4a89-8f34-021197a64582","revision":17,"capsule_sha256":"6f405eb73048650fcaf01320b3368454dacc41812aef2818e52588c3036a2d3d"}
{"seq":7314,"operation_id":"K447-02","ticket":"047","state":"rejected","reason":"stale_base_revision","current_revision":17}
```

Значит, сохранилась редакция 17. Редакцию 18 отклонили: обе отправки ссылались на базовую редакцию 16, а к моменту обработки второй сервер уже принял первую.

Берём тело POST из потока 1. Это JSON-контейнер с `object_id`, `revision`, `key_id`, `nonce`, `tag` и `payload`. Сохраняем исходные байты тела в `capsule.json` и сверяем его SHA-256 с `capsule_sha256` из события. JSON перед этим не форматируем: хеш считается по переданным байтам.

При сборке тела из DATA-фреймов нужно следить за повтором данных. Поле `http2.body.reassembled.data` уже содержит собранное тело. Если оно есть, используем его целиком, иначе склеиваем `http2.data.data` по направлению и номеру потока. Это реализовано в `decode_h2` в приложенном скрипте.

### Ищем ключ в базе

`CLIENT/CAPSULE.TXT` описывает формат контейнера: AES-256-GCM, поля `nonce`, `tag` и `payload` в Base64. Ключ нужно искать в клиентской таблице `keyring` по `key_id`. У нужного контейнера это `slot1/20261121/1530`.

Извлекаем базу вместе с WAL. Имена сохраняем парой, чтобы SQLite связывал файлы:

```bash
icat -o 2048 evidence/desk.img 517 > disk/client.sqlite
icat -o 2048 evidence/desk.img 519 > disk/client.sqlite-wal
```

В последнем сохранённом состоянии базы уже другой ключ — `slot1/20261121/1532`. Поэтому смотрим предыдущие состояния в WAL. В нём записаны изменённые страницы базы, а ненулевой размер базы в заголовке кадра отмечает конец зафиксированной транзакции. Применяем страницы по порядку и читаем `keyring` после каждого такого конца.

В [wal.py](files/wal.py) собран этот разбор: он проверяет контрольные суммы и salt, затем возвращает ключи из сохранённых состояний. Посмотреть нужный ключ можно так:

```bash
python3 - <<'PY'
from pathlib import Path
from files.wal import key_snapshots

for frame, rows in key_snapshots(Path("disk/client.sqlite")):
    for key_id, key in rows:
        if key_id == "slot1/20261121/1530":
            print(frame, key_id, key.hex())
PY
```

Нужные 32 байта есть в состояниях после кадров 1, 2 и 3. Берём последнее из них. При этом в хвосте WAL снова встречается старый `key_id`, но уже с другим ключом. Эта транзакция не завершена. Простое правило «взять последнее вхождение» здесь даёт неверный результат.

Есть и более короткий путь: найти строку `key_id` прямо в образе и проверить соседние 32-байтовые участки как ключи. Для этих файлов такой карвинг тоже работает. Верный вариант подтверждается GCM-тегом, поэтому полный разбор WAL — один из способов решения, а не обязательное условие.

### Получаем PDF и флаг

В `CAPSULE.TXT` также указан AAD — дополнительные данные для проверки GCM: `object_id + "/" + revision`, в UTF-8 без перевода строки. Для выбранного документа это:

```text
f7eb91dc-a206-4a89-8f34-021197a64582/17
```

Если тело POST уже сохранено в `capsule.json`, извлечь квитанцию можно этим кодом. Ключ берём из состояния после кадра 3:

```python
import base64
import io
import json
import zipfile
from pathlib import Path
from Crypto.Cipher import AES
from files.wal import key_snapshots

capsule = json.loads(Path("capsule.json").read_bytes())
key = next(
    material
    for frame, rows in key_snapshots(Path("disk/client.sqlite"))
    for key_id, material in rows
    if frame == 3 and key_id == capsule["key_id"]
)
cipher = AES.new(key, AES.MODE_GCM, nonce=base64.b64decode(capsule["nonce"]))
cipher.update(f'{capsule["object_id"]}/{capsule["revision"]}'.encode())
plaintext = cipher.decrypt_and_verify(
    base64.b64decode(capsule["payload"]),
    base64.b64decode(capsule["tag"]),
)
with zipfile.ZipFile(io.BytesIO(plaintext)) as archive:
    pdf = archive.read("receipt.pdf")
Path("result").mkdir(exist_ok=True)
Path("result/receipt.pdf").write_bytes(pdf)
```

Получаем ZIP, внутри которого лежит `receipt.pdf`. В квитанции указан заказ 047, редакция 17 и оператор **M07**. Для ответа переводим код оператора в нижний регистр: `m07`.

Хешируем извлечённый PDF без пересохранения:

```bash
sha256sum result/receipt.pdf
```

```text
663fbcfe1313627e749bc891ee527f7e37894e115c68966edaa2c9542783dcd1
```

Первые 12 символов — `663fbcfe1313`. Это хеш самого PDF; `capsule_sha256` из журнала относился к зашифрованному контейнеру.

Полное решение находится в [solve.py](files/solve.py), рядом нужен [wal.py](files/wal.py):

```bash
python3 files/solve.py evidence result
sha256sum result/receipt.pdf
```

**Флаг:** `RCPISS{047_m07_663fbcfe1313}`
