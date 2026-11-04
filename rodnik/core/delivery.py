"""Отправка очереди deliveries через мессенджеры."""

import asyncio
from collections.abc import Mapping
from typing import Protocol

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from rodnik.core.db import utcnow
from rodnik.core.models import Delivery

MAX_ATTEMPTS = 5


class Messenger(Protocol):
    async def send_text(self, external_id: str, text: str) -> None: ...


async def deliver_pending(
    session: AsyncSession, messengers: Mapping[str, Messenger], limit: int = 50
) -> int:
    """Отправляет пачку неотправленных сообщений. Возвращает число успешно отправленных."""
    batch = await session.scalars(
        select(Delivery)
        .where(
            Delivery.sent_at.is_(None),
            Delivery.attempts < MAX_ATTEMPTS,
            Delivery.channel.in_(list(messengers)),
        )
        .order_by(Delivery.id)
        .limit(limit)
    )
    sent = 0
    for item in batch:
        try:
            await messengers[item.channel].send_text(item.external_id, item.text)
        except Exception as e:
            item.attempts += 1
            item.last_error = str(e)[:500]
            logger.warning(f"Не доставлено {item.channel}:{item.external_id}: {e}")
            continue
        item.sent_at = utcnow()
        sent += 1
    await session.flush()
    return sent


async def run_forever(
    session_maker: async_sessionmaker[AsyncSession],
    messengers: Mapping[str, Messenger],
    interval: float = 2.0,
) -> None:
    while True:
        try:
            async with session_maker() as session:
                await deliver_pending(session, messengers)
                await session.commit()
        except Exception as e:
            logger.error(f"Ошибка доставки: {e}")
        await asyncio.sleep(interval)
