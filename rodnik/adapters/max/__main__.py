"""Отдельный запуск MAX-бота: python -m rodnik.adapters.max

Вместе с ботом отправляет очередь уведомлений, но только в MAX.
"""

import asyncio

from loguru import logger

from rodnik.adapters.max.bot import MaxMessenger, run
from rodnik.adapters.max.client import MaxClient
from rodnik.config import Settings
from rodnik.core import delivery
from rodnik.core.db import make_session_maker
from rodnik.core.models import Channel


async def main() -> None:
    settings = Settings()
    if not settings.MAX_BOT_TOKEN:
        logger.error("MAX_BOT_TOKEN не задан в .env")
        return
    session_maker = make_session_maker(settings.DB_URL)
    sender = MaxClient(settings.MAX_BOT_TOKEN)
    try:
        await asyncio.gather(
            run(settings, session_maker),
            delivery.run_forever(session_maker, {Channel.MAX: MaxMessenger(sender)}),
        )
    finally:
        await sender.close()


if __name__ == "__main__":
    asyncio.run(main())
