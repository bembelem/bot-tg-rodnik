# 03. WebApp API на новом ядре

Ветка `feat/webapp-api` от `multichannel`.
Файлы: `api/` -> `rodnik/api/`, `webapp/`, `tests/api/`.

## Что сделать

- Перенести `api/app.py` в `rodnik/api/app.py`, сессию брать из общего `session_maker` (передать при создании app или через dependency).
- `GET /api/shifts`: `events.list_active` и `events.slots_left`.
- `POST /api/register`:
  - подпись Telegram initData проверяется как сейчас; заявитель по `accounts.get_or_create(Channel.TELEGRAM, ...)`;
  - без подписи создается `Account` без Identity. Убрать хак с отрицательным хэшем телефона;
  - форма (`webapp/index.html`) спрашивает то же, что бот (сценарии 6 и 14): кто подает, участник, возраст, город, впервые, ответственный взрослый, галочка согласия;
  - каждая смена через `registrations.register(participant_name=..., guardian=..., submitted_by=..., consent=..., admins=settings.admins)`, ошибки (нет мест, неактивна, уже записан, неверный телефон, нет согласия) вернуть по каждой смене;
  - подтверждение пользователю через `notifications.to_account`, а не `bot.send_message`.
- Если по `docs/max-api.md` у MAX есть мини-приложения с подписанными данными, добавить проверку подписи MAX. Если нет, записать это в PR.
- Убрать `api` из `extend-exclude` в `pyproject.toml`.

## Готово, когда

- Тесты через `httpx.AsyncClient` и SQLite в памяти: список смен, заявка с подписью и без, нет мест, повторная заявка.
- Проверки из CLAUDE.md проходят.
- PR в `multichannel` открыт.
