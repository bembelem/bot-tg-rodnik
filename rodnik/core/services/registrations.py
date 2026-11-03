from collections.abc import Collection
from enum import StrEnum

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from rodnik.core import texts
from rodnik.core.models import Parent, Registration, RegistrationStatus
from rodnik.core.services import children, events, notifications
from rodnik.core.services.parents import Recipient


class RegisterError(StrEnum):
    EVENT_NOT_FOUND = "event_not_found"
    EVENT_INACTIVE = "event_inactive"
    CHILD_NOT_FOUND = "child_not_found"
    ALREADY_REGISTERED = "already_registered"
    NO_SLOTS = "no_slots"


class RegistrationError(Exception):
    def __init__(self, reason: RegisterError) -> None:
        super().__init__(reason)
        self.reason = reason


_WITH_DETAILS = (
    selectinload(Registration.event),
    selectinload(Registration.child),
    selectinload(Registration.parent).selectinload(Parent.identities),
)


async def register(
    session: AsyncSession,
    parent_id: int,
    event_id: int,
    *,
    child_id: int | None = None,
    participant_name: str | None = None,
    comment: str | None = None,
    admins: Collection[Recipient] = (),
) -> Registration:
    """Записывает ребенка из профиля или другого участника и уведомляет админов.

    Бросает RegistrationError, если записать нельзя.
    """
    if (child_id is None) == (participant_name is None):
        raise ValueError("нужен ровно один из child_id и participant_name")

    event = await events.get(session, event_id)
    if event is None:
        raise RegistrationError(RegisterError.EVENT_NOT_FOUND)
    if not event.is_active:
        raise RegistrationError(RegisterError.EVENT_INACTIVE)

    query = select(func.count(Registration.id)).where(
        Registration.event_id == event_id, Registration.status != RegistrationStatus.CANCELLED
    )
    if child_id is not None:
        child = await children.get_owned(session, parent_id, child_id)
        if child is None:
            raise RegistrationError(RegisterError.CHILD_NOT_FOUND)
        participant = child.full_name
        query = query.where(Registration.child_id == child_id)
    else:
        participant_name = participant_name.strip()
        participant = participant_name
        query = query.where(
            Registration.parent_id == parent_id,
            Registration.child_id.is_(None),
            func.lower(Registration.participant_name) == participant_name.lower(),
        )
    if await session.scalar(query):
        raise RegistrationError(RegisterError.ALREADY_REGISTERED)

    if await events.slots_left(session, event) == 0:
        raise RegistrationError(RegisterError.NO_SLOTS)

    reg = Registration(
        event_id=event_id,
        parent_id=parent_id,
        child_id=child_id,
        participant_name=participant_name,
        comment=comment,
    )
    session.add(reg)
    await session.flush()

    parent = await session.get(Parent, parent_id)
    await notifications.to_admins(
        session, admins, texts.new_registration(event, participant, parent.full_name)
    )
    return reg


async def list_for_parent(
    session: AsyncSession, parent_id: int, include_cancelled: bool = False
) -> list[Registration]:
    query = (
        select(Registration)
        .options(*_WITH_DETAILS)
        .where(Registration.parent_id == parent_id)
        .order_by(Registration.created_at)
    )
    if not include_cancelled:
        query = query.where(Registration.status != RegistrationStatus.CANCELLED)
    return list(await session.scalars(query))


async def get_for_parent(session: AsyncSession, parent_id: int, reg_id: int) -> Registration | None:
    return await session.scalar(
        select(Registration)
        .options(*_WITH_DETAILS)
        .where(Registration.id == reg_id, Registration.parent_id == parent_id)
    )


async def cancel_own(session: AsyncSession, parent_id: int, reg_id: int) -> bool:
    reg = await get_for_parent(session, parent_id, reg_id)
    if reg is None:
        return False
    reg.status = RegistrationStatus.CANCELLED
    await session.flush()
    return True


async def get_full(session: AsyncSession, reg_id: int) -> Registration | None:
    """Для админки: запись с событием, ребенком и родителем."""
    return await session.scalar(
        select(Registration).options(*_WITH_DETAILS).where(Registration.id == reg_id)
    )


async def list_for_event(session: AsyncSession, event_id: int) -> list[Registration]:
    result = await session.scalars(
        select(Registration)
        .options(*_WITH_DETAILS)
        .where(
            Registration.event_id == event_id,
            Registration.status != RegistrationStatus.CANCELLED,
        )
        .order_by(Registration.created_at)
    )
    return list(result)


async def set_status(
    session: AsyncSession, reg_id: int, status: RegistrationStatus
) -> Registration | None:
    """Меняет статус (действие админа) и уведомляет родителя во всех мессенджерах."""
    reg = await get_full(session, reg_id)
    if reg is None:
        return None
    reg.status = status
    await session.flush()
    await notifications.to_parent(session, reg.parent_id, texts.status_changed(reg))
    return reg


async def stats(session: AsyncSession) -> dict[str, int]:
    rows = await session.execute(
        select(Registration.status, func.count()).group_by(Registration.status)
    )
    by_status = dict(rows.tuples().all())
    return {
        "total": sum(by_status.values()),
        "confirmed": by_status.get(RegistrationStatus.CONFIRMED, 0),
        "pending": by_status.get(RegistrationStatus.PENDING, 0),
    }
