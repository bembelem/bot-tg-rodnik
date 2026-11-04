# 01. Telegram-адаптер на новом ядре

Ветка `feat/telegram-adapter` от `multichannel`.
Файлы: `bot/` -> `rodnik/adapters/telegram/`, `rodnik/main.py`, `amvera.yml`, `requirements.txt`, `README.md`, `tests/adapters/telegram/`.

## Что сделать

- Перенести `bot/user`, `bot/admin` в `rodnik/adapters/telegram/`, `bot/dao` и `bot/config.py` удалить. Экраны и клавиатуры сохранить (карта в `docs/bot-flow.md`).
- Все обращения к БД через `rodnik.core.services`. Родитель: `accounts.get_or_create(session, Channel.TELEGRAM, str(user.id), ...)`.
- Админ: `accounts.is_admin(session, account.id, settings.admins)` вместо `F.from_user.id.in_(ADMIN_IDS)`.
- Заявка по сценариям 6 и 14 из `docs/spec.md`: «Кого записываете?», участник, возраст, город, впервые (кнопки), ответственный взрослый (для родителя подставить из профиля и спросить «Верно?»), согласие кнопкой. Затем `registrations.register(..., admins=settings.admins)`, ошибки `RegistrationError` показать понятным текстом. Прямую отправку админам убрать.
- После заявки: что дальше (новичкам собеседование, бывалым анкета и взнос), кнопки «Записать еще одного» и «Есть вопросы».
- Смена статуса: `registrations.set_status`, прямую отправку заявителю убрать.
- Рассылка: `notifications.broadcast(session, message.text)`, простой текст.
- Профиль: привязанные мессенджеры и кнопка «Привязать другой мессенджер» (`linking.create_code`). Команда `/link КОД` (`linking.redeem_code`).
- «О лагере» и ответы на частые вопросы (смены, цены, что входит, как записаться, контакты) по `docs/camp-info.md`. Тексты положить в `rodnik/core/texts.py`, чтобы MAX показывал то же самое.
- `TelegramMessenger.send_text(external_id, text)` с `parse_mode=None`.
- Где в HTML подставляется ввод пользователя (имена, описание события), экранировать через `html.escape`.
- `rodnik/main.py`: `Settings`, `make_session_maker(settings.DB_URL)`, `alembic upgrade head` при старте, затем `asyncio.gather` из polling Telegram, FastAPI (`api.app`, пока задача 03 его не перенесет) и `delivery.run_forever(..., {Channel.TELEGRAM: TelegramMessenger(bot)})`.
- `amvera.yml`: `python3 -m rodnik.main`. `requirements.txt` через `uv export --no-dev --no-hashes -o requirements.txt`.
- Убрать `bot` из `extend-exclude` в `pyproject.toml`.

## Готово, когда

- Исправления логики сопровождаются тестом в core.
- Проверки из CLAUDE.md проходят.
- Ручная проверка на тестовом боте по сценариям 1-11 из `docs/spec.md`, результат в описании PR.
- PR в `multichannel` открыт.
