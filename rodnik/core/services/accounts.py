from collections.abc import Collection
from datetime import timedelta

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.core.db import utcnow
from rodnik.core.models import Account, Identity

# (channel, external_id)
Recipient = tuple[str, str]


async def get_by_identity(session: AsyncSession, channel: str, external_id: str) -> Account | None:
    return await session.scalar(
        select(Account)
        .join(Identity)
        .where(Identity.channel == channel, Identity.external_id == external_id)
    )


async def get_or_create(
    session: AsyncSession,
    channel: str,
    external_id: str,
    *,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
) -> tuple[Account, bool]:
    """Родитель по аккаунту мессенджера. Второй элемент: создан ли он сейчас."""
    account = await get_by_identity(session, channel, external_id)
    if account is not None:
        return account, False
    account = Account(username=username, first_name=first_name, last_name=last_name)
    account.identities.append(Identity(channel=channel, external_id=external_id))
    session.add(account)
    await session.flush()
    return account, True


async def create_offline(
    session: AsyncSession,
    *,
    first_name: str,
    last_name: str | None = None,
    phone: str | None = None,
) -> Account:
    """Заявитель без мессенджера, например записался по телефону. Уведомления ему не уходят."""
    account = Account(first_name=first_name.strip(), last_name=last_name, phone=phone)
    session.add(account)
    await session.flush()
    return account


async def set_phone(session: AsyncSession, account: Account, raw: str) -> str | None:
    """Сохраняет телефон заявителя в профиль. None, если это не номер."""
    # локальный импорт: registrations сам зависит от accounts
    from rodnik.core.services.registrations import normalize_phone

    phone = normalize_phone(raw)
    if phone is not None:
        account.phone = phone
        await session.flush()
    return phone


async def identities_of(session: AsyncSession, account_id: int) -> list[Identity]:
    result = await session.scalars(select(Identity).where(Identity.account_id == account_id))
    return list(result)


async def is_admin(session: AsyncSession, account_id: int, admins: Collection[Recipient]) -> bool:
    """Админ, если хотя бы один его аккаунт есть в списке админов из настроек."""
    return any(
        (i.channel, i.external_id) in admins for i in await identities_of(session, account_id)
    )


async def stats(session: AsyncSession) -> dict[str, int]:
    now = utcnow()

    def since(days: int):
        return func.sum(case((Account.created_at >= now - timedelta(days=days), 1), else_=0))

    row = (
        await session.execute(
            select(func.count(), since(1), since(7), since(30)).select_from(Account)
        )
    ).one()
    total, today, week, month = (v or 0 for v in row)
    return {"total": total, "today": today, "week": week, "month": month}
