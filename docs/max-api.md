# MAX Bot API: заметки

Официальная документация: https://dev.max.ru/docs-api. Сверяйтесь с ней, а не с памятью модели.

Python-библиотеки (все неофициальные, выбор в задаче 02):
- `maxapi-sdk` (импорт `maxapi`): polling и webhook, роутинг, FSM. https://pypi.org/project/maxapi-sdk/
- `maxbot-chatbot-python` / `maxbot-api-client-python` от GREEN-API: https://green-api.com/max-bot-api/docs/sdk/python
- Запасной вариант: тонкий клиент на httpx поверх REST API.

## Заполнить в задаче 02

- Регистрация бота и получение токена, условия для владельца.
- Long polling: формат апдейта сообщения и нажатия кнопки.
- Как получить id пользователя и отправить ему сообщение (по user_id или chat_id). Это `external_id` в `Identity`.
- Inline-кнопки: формат, ограничения на payload и число кнопок.
- Можно ли редактировать сообщение с кнопками (в Telegram экраны меняются через edit_text).
- Форматирование текста.
- Лимиты запросов.
- Мини-приложения: можно ли открыть `webapp/` и как проверить подпись данных пользователя (для задачи 03).
