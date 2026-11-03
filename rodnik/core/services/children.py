from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.core.models import Child, Registration


async def list_for_account(session: AsyncSession, account_id: int) -> list[Child]:
    result = await session.scalars(
        select(Child).where(Child.account_id == account_id).order_by(Child.id)
    )
    return list(result)


async def add(
    session: AsyncSession,
    account_id: int,
    first_name: str,
    last_name: str,
    birth_date: date | None = None,
    notes: str | None = None,
) -> Child:
    child = Child(
        account_id=account_id,
        first_name=first_name.strip(),
        last_name=last_name.strip(),
        birth_date=birth_date,
        notes=notes,
    )
    session.add(child)
    await session.flush()
    return child


async def get_owned(session: AsyncSession, account_id: int, child_id: int) -> Child | None:
    """Ребенок, только если он принадлежит этому родителю."""
    return await session.scalar(
        select(Child).where(Child.id == child_id, Child.account_id == account_id)
    )


async def delete_owned(session: AsyncSession, account_id: int, child_id: int) -> bool:
    """Удаляет ребенка вместе с его записями."""
    if await get_owned(session, account_id, child_id) is None:
        return False
    await session.execute(delete(Registration).where(Registration.child_id == child_id))
    await session.execute(delete(Child).where(Child.id == child_id))
    await session.flush()
    return True
