# MAX Bot API: заметки

Официальная документация: https://dev.max.ru/docs-api. Сверяйтесь с ней, а не с памятью модели.
OpenAPI-схема: https://github.com/max-messenger/api-schema (`schema.yaml`).
Сверено 04.11.2026.

## Выбор клиента

Тонкий клиент на httpx: `rodnik/adapters/max/client.py`.

- Официальной библиотеки для Python нет, есть только для JS/TS и Go. Python-библиотеки (`maxapi-sdk`, GREEN-API) неофициальные, за изменениями API (новый домен, токен только в заголовке) успевают не сразу.
- Нужно пять методов: `GET /updates`, `POST /messages`, `POST /answers`, `PUT /messages`, `GET /me`. Клиент на них короче, чем обвязка вокруг чужого роутера и FSM.
- Разбор апдейтов (`updates.py`) отделен от сети и проверяется тестами на примерах из схемы.
- Состояние пошаговых сценариев: словарь по user_id в памяти (`state.py`). При перезапуске незаконченный ввод теряется, как и с MemoryStorage в aiogram.

Рассмотренные библиотеки:
- `maxapi-sdk` (импорт `maxapi`): polling и webhook, роутинг, FSM. https://pypi.org/project/maxapi-sdk/
- `maxbot-chatbot-python` / `maxbot-api-client-python` от GREEN-API: https://green-api.com/max-bot-api/docs/sdk/python

## Бот и токен

- Владелец: юрлицо, ИП или самозанятый, резидент РФ. Профиль организации на https://business.max.ru/self, верификация, затем создание бота и модерация. Нужен профиль в MAX на тот же номер телефона.
- Токен: «Чат-боты» → «Настройки» на business.max.ru. В `.env` как `MAX_BOT_TOKEN`.

## Запросы

- Базовый URL `https://platform-api2.max.ru`. Старый `platform-api.max.ru` устарел.
- Токен только в заголовке `Authorization: <token>` (без `Bearer`). Через query больше не принимается.
- **Сертификат.** `platform-api2.max.ru` подписан «Russian Trusted Sub CA» Минцифры, его нет в certifi. Корневой сертификат лежит в `rodnik/adapters/max/russian_trusted_root_ca.pem` (с https://gu-st.ru/content/Other/doc/russian_trusted_root_ca.cer, SHA-256 `D2:6D:2D:02:31:B7:C3:9F:92:CC:73:85:12:BA:54:10:35:19:E4:40:5D:68:B5:BD:70:3E:97:88:CA:8E:CF:31`, действует до 27.02.2032). Клиент доверяет certifi и этому корню.
- Ответы JSON, ошибки: `{"code": "...", "message": "..."}`, коды 400, 401, 404, 405, 429, 503.

## Лимиты

- 30 запросов в секунду на бота. Клиент держит паузу между запросами.
- Не больше 2 сообщений, правок или ответов на callback в секунду в один диалог.
- 429 при превышении. Очередь deliveries повторит отправку на следующем проходе.

## Получение апдейтов

Long polling: `GET /updates?marker=&timeout=&limit=&types=`.
- `timeout` 0-90 с, по умолчанию 30; `limit` 1-1000, по умолчанию 100; `types` через запятую.
- Ответ `{"updates": [...], "marker": N}`. Следующий запрос с этим `marker`, все предыдущие апдейты считаются прочитанными. Без `marker` приходит только последнее обновление.
- Документация: long polling ограничен по скорости и сроку хранения, для production рекомендован webhook (`POST /subscriptions`, только HTTPS с доверенным сертификатом). Одновременно webhook и polling нельзя. Сейчас адаптер работает на polling; переход на webhook через FastAPI на Amvera: отдельная задача.

Типы, которые нужны боту:

```json
{"update_type": "bot_started", "timestamp": 1700000000000, "chat_id": 555,
 "user": {"user_id": 42, "first_name": "Анна", "last_name": null, "username": "anna", "is_bot": false},
 "payload": null, "user_locale": "ru"}
```
Приходит, когда пользователь нажал «Начать». `payload` из диплинка.

```json
{"update_type": "message_created", "timestamp": 1700000000000,
 "message": {"sender": {"user_id": 42, "first_name": "Анна", ...},
             "recipient": {"chat_id": 555, "chat_type": "dialog", "user_id": 7},
             "timestamp": 1700000000000,
             "body": {"mid": "mid.abc", "seq": 1, "text": "/start", "attachments": null}}}
```

```json
{"update_type": "message_callback", "timestamp": 1700000000000,
 "callback": {"timestamp": 1700000000000, "callback_id": "cb.1", "payload": "events",
              "user": {"user_id": 42, "first_name": "Анна", ...}},
 "message": {...исходное сообщение с клавиатурой, может быть null...}, "user_locale": "ru"}
```

## id пользователя

- `user.user_id` (int64) у отправителя и нажавшего кнопку. Это `external_id` в `Identity` (строкой).
- Отправка в личку по `POST /messages?user_id=<id>`, chat_id диалога не нужен.
- `/start` может прийти и как `bot_started`, и как текст `/start`: бот обрабатывает оба.

## Отправка и кнопки

`POST /messages?user_id=` с телом `{"text": "...", "attachments": [...], "format": null, "notify": true}`.
- Текст до 4000 символов.
- `format`: `markdown` или `html`. Без поля текст простой. Бот разметку не использует.
- Клавиатура: вложение `{"type": "inline_keyboard", "payload": {"buttons": [[...], ...]}}`.
  - До 30 рядов, до 7 кнопок в ряду; если в ряду есть `link`, `open_app`, `request_contact`, `request_geo_location`, то до 3.
  - Текст кнопки 1-128 символов. `payload` callback-кнопки до 1024 символов.
  - Типы: `callback` (`payload`), `link` (`url` до 2048), `request_contact`, `request_geo_location`, `open_app`, `message`, `clipboard`.
- Ответ: объект `message`, id сообщения в `message.body.mid`.

## Нажатие кнопки и смена экрана

- `POST /answers?callback_id=` с телом `{"message": NewMessageBody, "notification": "текст"}`.
  - `message` заменяет исходное сообщение с кнопками. Так бот меняет экран, как `edit_text` в Telegram.
  - `notification`: одноразовое всплывающее уведомление.
- `PUT /messages?message_id=` правит сообщение бота. Сообщения с inline-клавиатурой в диалоге можно править без ограничения срока, остальные 7 суток. Ответ `{"success": true}`.
- `attachments: []` убирает клавиатуру, отсутствие поля оставляет ее как есть.

## Мини-приложения

- Кнопка `open_app` открывает мини-приложение, привязанное к боту на платформе: поле `web_app` это username бота, к которому привязано приложение, а не произвольный URL. Пока мини-приложение не зарегистрировано, бот дает обычную кнопку `link` на `WEBAPP_URL`, и форма открывается без данных пользователя.
- Данные запуска: `window.WebApp.InitData` (MAX Bridge, https://dev.max.ru/docs/webapps/bridge/). Поля `query_id`, `auth_date`, `user` (JSON), `chat` (JSON), `hash`.
- Проверка подписи (https://dev.max.ru/docs/webapps/validation/), для задачи 03:
  1. Разобрать строку по `&`, URL-декодировать значения (могут быть закодированы дважды), вынуть `hash`.
  2. Отсортировать пары по ключу, собрать `key=value` через `\n`.
  3. `secret = HMAC_SHA256(key=b"WebAppData", msg=BOT_TOKEN)`.
  4. `hex(HMAC_SHA256(key=secret, msg=строка))` сравнить с `hash` через `hmac.compare_digest`.
  Порядок аргументов в шаге 3 такой же, как у Telegram WebApp: ключ это строка `WebAppData`.
