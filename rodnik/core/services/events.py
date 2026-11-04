from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy import delete as sql_delete
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.core.models import ACTIVE_STATUSES, Event, EventKind, Registration


def assign_images(events: list[Event], presets: list[str]) -> dict[int, str]:
    """Картинка каждого события: своя или первая свободная из набора.

    Свободные раздаются по порядку id, поэтому у события картинка не меняется,
    пока не изменился состав событий. Если набор кончился, идем по кругу.
    """
    result = {e.id: e.image for e in events if e.image}
    if not presets:
        return result
    used = set(result.values())
    free = [p for p in presets if p not in used]
    for i, event in enumerate(sorted((e for e in events if not e.image), key=lambda e: e.id)):
        result[event.id] = free[i] if i < len(free) else presets[event.id % len(presets)]
    return result


async def list_active(session: AsyncSession) -> list[Event]:
    result = await session.scalars(
        select(Event).where(Event.is_active.is_(True)).order_by(Event.start_date)
    )
    return list(result)


async def list_all(session: AsyncSession) -> list[Event]:
    result = await session.scalars(select(Event).order_by(Event.is_active.desc(), Event.start_date))
    return list(result)


async def get(session: AsyncSession, event_id: int) -> Event | None:
    return await session.get(Event, event_id)


async def participants_count(session: AsyncSession, event_id: int) -> int:
    """Занятые места: ребенок и сопровождающие родители каждой активной заявки."""
    seats = (
        1
        + case((Registration.companion1.is_not(None), 1), else_=0)
        + case((Registration.companion2.is_not(None), 1), else_=0)
    )
    return (
        await session.scalar(
            select(func.sum(seats)).where(
                Registration.event_id == event_id, Registration.status.in_(ACTIVE_STATUSES)
            )
        )
        or 0
    )


async def slots_left(session: AsyncSession, event: Event) -> int | None:
    """Свободные места, None если без ограничений."""
    if event.max_participants is None:
        return None
    return max(0, event.max_participants - await participants_count(session, event.id))


async def create(
    session: AsyncSession,
    title: str,
    description: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    price: int = 0,
    max_participants: int | None = None,
    age_min: int | None = None,
    age_max: int | None = None,
    kind: EventKind = EventKind.SHIFT,
    with_parents: bool = False,
) -> Event:
    event = Event(
        kind=kind,
        with_parents=with_parents,
        title=title,
        description=description,
        start_date=start_date,
        end_date=end_date,
        price=price,
        max_participants=max_participants,
        age_min=age_min,
        age_max=age_max,
        is_active=True,
    )
    session.add(event)
    await session.flush()
    return event


async def set_active(session: AsyncSession, event_id: int, is_active: bool) -> Event | None:
    event = await get(session, event_id)
    if event is not None:
        event.is_active = is_active
        await session.flush()
    return event


async def delete(session: AsyncSession, event_id: int) -> bool:
    """Удаляет событие вместе с записями на него."""
    if await get(session, event_id) is None:
        return False
    await session.execute(sql_delete(Registration).where(Registration.event_id == event_id))
    await session.execute(sql_delete(Event).where(Event.id == event_id))
    await session.flush()
    return True
