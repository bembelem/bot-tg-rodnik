from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, User
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from rodnik.core.models import Channel
from rodnik.core.services import accounts


class SessionMiddleware(BaseMiddleware):
    """Сессия БД и заявитель на каждый апдейт. Коммит после обработчика."""

    def __init__(self, session_maker: async_sessionmaker[AsyncSession]) -> None:
        self.session_maker = session_maker

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        async with self.session_maker() as session:
            data["session"] = session
            user: User | None = data.get("event_from_user")
            if user is not None:
                account, created = await accounts.get_or_create(
                    session,
                    Channel.TELEGRAM,
                    str(user.id),
                    username=user.username,
                    first_name=user.first_name,
                    last_name=user.last_name,
                )
                data["account"] = account
                data["account_created"] = created
            try:
                result = await handler(event, data)
            except Exception:
                await session.rollback()
                raise
            await session.commit()
            return result
