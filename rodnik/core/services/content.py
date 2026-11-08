"""Получение редактируемых текстов ботов с безопасным fallback."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.core.content import CONTENT_DEFAULTS
from rodnik.core.models import BotContent


async def get(session: AsyncSession, key: str) -> str:
    result = await session.execute(select(BotContent.value).where(BotContent.key == key))
    value = result.scalar_one_or_none()
    if value is not None:
        return value
    return CONTENT_DEFAULTS[key][1]
