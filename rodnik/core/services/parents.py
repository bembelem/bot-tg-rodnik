from collections.abc import Collection
from datetime import timedelta

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.core.db import utcnow
from rodnik.core.models import Identity, Parent

# (channel, external_id)
Recipient = tuple[str, str]


async def get_by_identity(session: AsyncSession, channel: str, external_id: str) -> Parent | None:
    return await session.scalar(
        select(Parent)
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
) -> tuple[Parent, bool]:
    """Родитель по аккаунту мессенджера. Второй элемент: создан ли он сейчас."""
    parent = await get_by_identity(session, channel, external_id)
    if parent is not None:
        return parent, False
    parent = Parent(username=username, first_name=first_name, last_name=last_name)
    parent.identities.append(Identity(channel=channel, external_id=external_id))
    session.add(parent)
    await session.flush()
    return parent, True


async def identities_of(session: AsyncSession, parent_id: int) -> list[Identity]:
    result = await session.scalars(select(Identity).where(Identity.parent_id == parent_id))
    return list(result)


async def is_admin(session: AsyncSession, parent_id: int, admins: Collection[Recipient]) -> bool:
    """Админ, если хотя бы один его аккаунт есть в списке админов из настроек."""
    return any(
        (i.channel, i.external_id) in admins for i in await identities_of(session, parent_id)
    )


async def stats(session: AsyncSession) -> dict[str, int]:
    now = utcnow()

    def since(days: int):
        return func.sum(case((Parent.created_at >= now - timedelta(days=days), 1), else_=0))

    row = (
        await session.execute(
            select(func.count(), since(1), since(7), since(30)).select_from(Parent)
        )
    ).one()
    total, today, week, month = (v or 0 for v in row)
    return {"total": total, "today": today, "week": week, "month": month}
