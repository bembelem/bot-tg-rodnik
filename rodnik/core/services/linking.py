import secrets
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.core.db import utcnow
from rodnik.core.models import Child, Identity, LinkCode, Parent, Registration

CODE_TTL = timedelta(minutes=10)


class LinkResult(StrEnum):
    LINKED = "linked"
    ALREADY_LINKED = "already_linked"
    INVALID = "invalid"


async def create_code(session: AsyncSession, parent_id: int, now: datetime | None = None) -> str:
    now = now or utcnow()
    code = secrets.token_hex(3).upper()
    session.add(LinkCode(code=code, parent_id=parent_id, expires_at=now + CODE_TTL))
    await session.flush()
    return code


async def redeem_code(
    session: AsyncSession,
    code: str,
    channel: str,
    external_id: str,
    now: datetime | None = None,
) -> LinkResult:
    """Привязывает аккаунт к владельцу кода. Код одноразовый."""
    now = now or utcnow()
    link = await session.scalar(select(LinkCode).where(LinkCode.code == code.strip().upper()))
    if link is None:
        return LinkResult.INVALID
    await session.delete(link)
    if link.expires_at < now:
        await session.flush()
        return LinkResult.INVALID

    target_id = link.parent_id
    identity = await session.scalar(
        select(Identity).where(Identity.channel == channel, Identity.external_id == external_id)
    )
    if identity is None:
        session.add(Identity(parent_id=target_id, channel=channel, external_id=external_id))
        await session.flush()
        return LinkResult.LINKED
    if identity.parent_id == target_id:
        await session.flush()
        return LinkResult.ALREADY_LINKED

    old_id = identity.parent_id
    identity.parent_id = target_id
    await session.flush()
    await _merge_if_orphan(session, old_id, target_id)
    return LinkResult.LINKED


async def _merge_if_orphan(session: AsyncSession, old_id: int, target_id: int) -> None:
    """Если у старого родителя не осталось аккаунтов, переносим его детей и записи."""
    left = await session.scalar(select(func.count()).where(Identity.parent_id == old_id))
    if left:
        return
    await session.execute(
        update(Child).where(Child.parent_id == old_id).values(parent_id=target_id)
    )
    await session.execute(
        update(Registration).where(Registration.parent_id == old_id).values(parent_id=target_id)
    )
    await session.execute(delete(LinkCode).where(LinkCode.parent_id == old_id))
    await session.execute(delete(Parent).where(Parent.id == old_id))
    await session.flush()
