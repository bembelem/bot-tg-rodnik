# 02. MAX-адаптер

Ветка `feat/max-adapter` от `multichannel`.
Файлы: `rodnik/adapters/max/`, `docs/max-api.md`, `tests/adapters/max/`, зависимость в `pyproject.toml`.

## Что сделать

- Изучить официальную документацию, заполнить `docs/max-api.md`. Выбрать библиотеку или тонкий клиент на httpx, записать выбор и причину.
- Сценарии 1-11 из `docs/spec.md` только через `rodnik.core.services`. Экраны по смыслу как в Telegram (`docs/bot-flow.md`), но под возможности MAX.
- Заявитель: `accounts.get_or_create(session, Channel.MAX, str(user_id), ...)`. Админы: `accounts.is_admin(..., settings.admins)`.
- Заявка по сценариям 6 и 14 так же, как в задаче 01: кто подает, участник, анкета, ответственный взрослый, согласие, затем `registrations.register(..., admins=settings.admins)`.
- Справочные тексты брать из `rodnik/core/texts.py` (их добавит задача 01). Если 01 еще не смержена, временно взять из `docs/camp-info.md` и пометить TODO.
- Пошаговые сценарии требуют состояния. FSM из библиотеки или словарь по user_id в памяти.
- `MaxMessenger.send_text(external_id, text)` для очереди уведомлений.
- `async def run(settings, session_maker)` в `rodnik/adapters/max/bot.py` и `python -m rodnik.adapters.max` для отдельного запуска. В `rodnik/main.py` не подключать, это сделает оркестратор после 01.
- Токен `MAX_BOT_TOKEN`, админы `MAX_ADMIN_IDS` (уже в `rodnik/config.py`).

## Готово, когда

- Тесты разбора апдейтов MAX без сети, на примерах из документации.
- Проверки из CLAUDE.md проходят.
- Ручная проверка на тестовом боте MAX по сценариям 1-11, включая привязку к Telegram кодом. Результат в PR.
- PR в `multichannel` открыт.
