# Лагерь «Родник»

Бот для записи детей в лагерь. Работает в Telegram и MAX с общей базой: родитель может привязать оба мессенджера и получать уведомления в оба.

## Стек

Python 3.13, uv, aiogram 3, SQLAlchemy 2 (async) + Alembic, SQLite, FastAPI (WebApp), pytest, ruff, import-linter. Деплой на Amvera (`amvera.yml`, ставит зависимости из `requirements.txt`).

## Команды

```
uv sync                         # зависимости
uv run pytest                   # тесты
uv run ruff check .             # линтер
uv run ruff format .            # форматирование
uv run lint-imports             # границы модулей
uv run alembic upgrade head     # миграции (DB_URL из окружения)
uv export --no-dev --no-hashes -o requirements.txt   # после изменения зависимостей
```

Задача готова, когда проходят: `pytest`, `ruff check .`, `ruff format --check .`, `lint-imports`.

## Структура

Задачи 01-04 смержены: старые `bot/` и `api/` перенесены, все собрано в `rodnik/main.py`. Задача 05 (Google Таблица) еще не сделана.

```
rodnik/
  core/               логика, общая для всех мессенджеров
    models.py         Account, Identity, Child, Event, Registration, LinkCode, Delivery
    services/         accounts, linking, children, events, registrations, notifications
    delivery.py       отправка очереди deliveries через мессенджеры
    texts.py          общие тексты уведомлений
  adapters/
    telegram/         aiogram: экраны, клавиатуры, FSM (задача 01)
    max/              MAX Bot API (задача 02)
  api/                FastAPI для WebApp (задача 03)
  admin/              веб-админка на SQLAdmin, /admin (задача 04)
  sheets/             выгрузка в Google Таблицу (задача 05)
  config.py           настройки из .env
  main.py             запуск всего в одном процессе (задача 01)
migrations/           Alembic
webapp/               форма записи (Mini App)
tests/                тесты core на SQLite в памяти
docs/                 спека, задачи, заметки по MAX API
```

## Правила

- `rodnik.core` не импортирует адаптеры, API, админку, aiogram, fastapi и sqladmin. Проверяет `lint-imports`.
- Веб-админка меняет данные с последствиями (статус, новая запись, удаление) только через `rodnik.core.services`, как и бот.
- Адаптер отвечает только за экраны, клавиатуры и FSM. Проверки и изменения данных делаются через `rodnik.core.services`. Если адаптеру нужна новая операция, она добавляется в core с тестом.
- `Account` это заявитель, тот, кто пишет боту: родитель, сам участник-подросток или другой человек. Определяется по `Identity(channel, external_id)`, а не по telegram_id: `accounts.get_or_create(session, channel, external_id, ...)`.
- У каждой заявки обязательны ответственный взрослый (`Guardian`: ФИО и телефон), кто подал (`Submitter`) и согласие на обработку данных. Проверяет `registrations.register`. Если заявитель родитель, экран подставляет его имя и телефон, но дает их поправить.
- Любое сообщение пользователю, кроме прямого ответа на его действие, идет через `core.services.notifications` (очередь deliveries). Прямой `bot.send_message` для уведомлений запрещен.
- Тексты уведомлений простые, без HTML и Markdown: их получают оба мессенджера.
- Все операции с данными аккаунта проверяют владельца (`get_owned`, `get_for_account`, `cancel_own`). Id из callback-данных не доверяем.
- Изменение схемы БД только через новую миграцию Alembic и тест на нее.
- Токены только в `.env` (шаблон `.env.example`).
- Сценарии описаны в `docs/spec.md`. Новый сценарий: сначала спека, потом тест, потом код.

## Справка

- `docs/bot-flow.md`: UML-диаграммы. Сценарий текущего бота в BotMan, карта экранов и callback-данных нового бота, последовательности записи и привязки, модель данных. Смотри перед правкой экранов.
- `docs/camp-info.md`: смены, цены, скидки, что входит, как записаться, контакты. Тексты бота про лагерь берутся отсюда.

## Стиль кода

- Комментарии короткие и только там, где неочевидно. Без длинных тире.
- Простой код: функции-сервисы, принимающие `AsyncSession`, без DAO-классов и лишних абстракций.
- Транзакцию коммитит вызывающий (адаптер или API), сервисы делают только `flush`.

## Параллельные сессии

- Задачи лежат в `docs/tasks/`. Одна задача: одна ветка от `multichannel`, один PR в `multichannel`.
- Сессия трогает только файлы своей задачи. Изменения в `rodnik/core/` из задач адаптеров: отдельный коммит с тестом и пометкой в описании PR.
- `main` это то, что сейчас задеплоено. В него мержится `multichannel`, когда все задачи готовы.
- По MAX API сверяйся с `docs/max-api.md` и официальной документацией, не додумывай по аналогии с Telegram.
