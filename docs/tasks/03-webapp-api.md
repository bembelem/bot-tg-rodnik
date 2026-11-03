# 03. WebApp API на новом ядре

Ветка `feat/webapp-api` от `multichannel`.
Файлы: `api/` -> `rodnik/api/`, `webapp/`, `tests/api/`.

## Что сделать

- Перенести `api/app.py` в `rodnik/api/app.py`, сессию брать из общего `session_maker` (передать при создании app или через dependency).
- `GET /api/shifts`: `events.list_active` и `events.slots_left`.
- `POST /api/register`:
  - подпись Telegram initData проверяется как сейчас; родитель по `parents.get_or_create(Channel.TELEGRAM, ...)`;
  - без подписи создается `Parent` без Identity с телефоном. Убрать хак с отрицательным хэшем телефона;
  - каждая смена через `registrations.register(participant_name=..., comment=..., admins=settings.admins)`, ошибки (нет мест, неактивна, уже записан) вернуть по каждой смене;
  - подтверждение пользователю через `notifications.to_parent`, а не `bot.send_message`.
- Если по `docs/max-api.md` у MAX есть мини-приложения с подписанными данными, добавить проверку подписи MAX. Если нет, записать это в PR.
- Убрать `api` из `extend-exclude` в `pyproject.toml`.

## Готово, когда

- Тесты через `httpx.AsyncClient` и SQLite в памяти: список смен, заявка с подписью и без, нет мест, повторная заявка.
- Проверки из CLAUDE.md проходят.
- PR в `multichannel` открыт.
