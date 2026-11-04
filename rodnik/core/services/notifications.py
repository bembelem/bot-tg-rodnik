"""Уведомления не отправляются напрямую, а кладутся в deliveries. Отправляет core.delivery."""

from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.core.models import Delivery, Identity
from rodnik.core.services.accounts import Recipient


def _enqueue(session: AsyncSession, recipients: Collection[Recipient], text: str) -> int:
    for channel, external_id in recipients:
        session.add(Delivery(channel=channel, external_id=external_id, text=text))
    return len(recipients)


async def to_account(session: AsyncSession, account_id: int, text: str) -> int:
    """Во все мессенджеры родителя. Возвращает число поставленных в очередь сообщений."""
    rows = await session.execute(
        select(Identity.channel, Identity.external_id).where(Identity.account_id == account_id)
    )
    count = _enqueue(session, [tuple(r) for r in rows], text)
    await session.flush()
    return count


async def to_admins(session: AsyncSession, admins: Collection[Recipient], text: str) -> int:
    """Админам из настроек и во все привязанные к ним мессенджеры."""
    recipients = set(admins)
    for channel, external_id in admins:
        account_id = await session.scalar(
            select(Identity.account_id).where(
                Identity.channel == channel, Identity.external_id == external_id
            )
        )
        if account_id is not None:
            rows = await session.execute(
                select(Identity.channel, Identity.external_id).where(
                    Identity.account_id == account_id
                )
            )
            recipients.update(tuple(r) for r in rows)
    count = _enqueue(session, recipients, text)
    await session.flush()
    return count


async def broadcast(session: AsyncSession, text: str) -> int:
    """Всем родителям во все их мессенджеры."""
    rows = await session.execute(select(Identity.channel, Identity.external_id))
    count = _enqueue(session, [tuple(r) for r in rows], text)
    await session.flush()
    return count
