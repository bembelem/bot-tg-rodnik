from aiogram.filters import Filter
from aiogram.types import TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.config import Settings
from rodnik.core.models import Account
from rodnik.core.services import accounts


class IsAdmin(Filter):
    """Админ по любому привязанному мессенджеру (ADMIN_IDS или MAX_ADMIN_IDS)."""

    async def __call__(
        self, event: TelegramObject, session: AsyncSession, account: Account, settings: Settings
    ) -> bool:
        return await accounts.is_admin(session, account.id, settings.admins)
