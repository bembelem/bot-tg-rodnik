"""Стикеры набора Родника для редких событий в диалоге."""

from aiogram.types import Message
from loguru import logger

WELCOME = "CAACAgIAAxkBAAICXWrvzuAAAYGdmRU9f1rmj5Cawiw_YwACj60AAu2_eEtZ7UAdI15dhD0E"
SUCCESS = "CAACAgIAAxkBAAICX2rvzuM-8je8ZtenIf7bVuAyIKuIAAJVqgACbECBS9nVYbT85Ng3PQQ"
ERROR = "CAACAgIAAxkBAAICYWrvzuUUeCiUY-dM0QABCMd2uZoHTgACR6sAAoeXgEsU2iJSxIGQ9j0E"


async def send(message: Message, file_id: str) -> None:
    """Стикер не должен блокировать основной ответ бота при проблемах сети."""
    try:
        await message.answer_sticker(sticker=file_id)
    except Exception as exc:  # Telegram can temporarily timeout independently of the bot flow.
        logger.warning(f"Не удалось отправить стикер Telegram: {exc!r}")
