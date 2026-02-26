from datetime import datetime, UTC, timedelta
from typing import Optional, List, Dict

from loguru import logger
from sqlalchemy import select, func, case, and_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from bot.dao.base import BaseDAO
from bot.dao.models import Parent, Child, Event, Registration


class ParentDAO(BaseDAO[Parent]):
    model = Parent

    @classmethod
    async def get_with_children(cls, session: AsyncSession, telegram_id: int) -> Optional[Parent]:
        try:
            result = await session.execute(
                select(Parent)
                .options(selectinload(Parent.children))
                .filter(Parent.telegram_id == telegram_id)
            )
            return result.scalar_one_or_none()
        except SQLAlchemyError as e:
            logger.error(f"Ошибка get_with_children: {e}")
            return None

    @classmethod
    async def get_statistics(cls, session: AsyncSession) -> Dict:
        try:
            now = datetime.now(UTC)
            query = select(
                func.count().label('total'),
                func.sum(case((cls.model.created_at >= now - timedelta(days=1), 1), else_=0)).label('today'),
                func.sum(case((cls.model.created_at >= now - timedelta(days=7), 1), else_=0)).label('week'),
                func.sum(case((cls.model.created_at >= now - timedelta(days=30), 1), else_=0)).label('month'),
            )
            result = await session.execute(query)
            row = result.fetchone()
            return {
                'total': row.total or 0,
                'today': row.today or 0,
                'week': row.week or 0,
                'month': row.month or 0,
            }
        except SQLAlchemyError as e:
            logger.error(f"Ошибка get_statistics: {e}")
            raise

    @classmethod
    async def get_registrations_with_details(cls, session: AsyncSession, telegram_id: int) -> List[Registration]:
        try:
            result = await session.execute(
                select(Parent)
                .options(
                    selectinload(Parent.registrations)
                    .selectinload(Registration.event),
                    selectinload(Parent.registrations)
                    .selectinload(Registration.child),
                )
                .filter(Parent.telegram_id == telegram_id)
            )
            parent = result.scalar_one_or_none()
            if parent is None:
                return []
            return parent.registrations
        except SQLAlchemyError as e:
            logger.error(f"Ошибка get_registrations_with_details: {e}")
            return []


class ChildDAO(BaseDAO[Child]):
    model = Child

    @classmethod
    async def get_children_of_parent(cls, session: AsyncSession, parent_id: int) -> List[Child]:
        try:
            result = await session.execute(
                select(Child).filter(Child.parent_id == parent_id)
            )
            return list(result.scalars().all())
        except SQLAlchemyError as e:
            logger.error(f"Ошибка get_children_of_parent: {e}")
            return []


class EventDAO(BaseDAO[Event]):
    model = Event

    @classmethod
    async def get_active_events(cls, session: AsyncSession) -> List[Event]:
        try:
            result = await session.execute(
                select(Event).filter(Event.is_active == True).order_by(Event.start_date)
            )
            return list(result.scalars().all())
        except SQLAlchemyError as e:
            logger.error(f"Ошибка get_active_events: {e}")
            return []

    @classmethod
    async def get_with_registrations(cls, session: AsyncSession, event_id: int) -> Optional[Event]:
        try:
            result = await session.execute(
                select(Event)
                .options(
                    selectinload(Event.registrations)
                    .selectinload(Registration.parent),
                    selectinload(Event.registrations)
                    .selectinload(Registration.child),
                )
                .filter(Event.id == event_id)
            )
            return result.scalar_one_or_none()
        except SQLAlchemyError as e:
            logger.error(f"Ошибка get_with_registrations: {e}")
            return None

    @classmethod
    async def get_participants_count(cls, session: AsyncSession, event_id: int) -> int:
        try:
            result = await session.execute(
                select(func.count(Registration.id))
                .filter(
                    Registration.event_id == event_id,
                    Registration.status.in_(['pending', 'confirmed'])
                )
            )
            return result.scalar() or 0
        except SQLAlchemyError as e:
            logger.error(f"Ошибка get_participants_count: {e}")
            return 0

    @classmethod
    async def get_all_with_stats(cls, session: AsyncSession) -> List[Dict]:
        """Все события с количеством участников"""
        try:
            events = await session.execute(
                select(Event).order_by(Event.is_active.desc(), Event.start_date)
            )
            events_list = list(events.scalars().all())
            result = []
            for event in events_list:
                count = await cls.get_participants_count(session, event.id)
                result.append({'event': event, 'count': count})
            return result
        except SQLAlchemyError as e:
            logger.error(f"Ошибка get_all_with_stats: {e}")
            return []


class RegistrationDAO(BaseDAO[Registration]):
    model = Registration

    @classmethod
    async def is_already_registered(
        cls,
        session: AsyncSession,
        event_id: int,
        parent_id: int,
        child_id: Optional[int] = None
    ) -> bool:
        try:
            if child_id:
                query = select(Registration).filter(
                    and_(
                        Registration.event_id == event_id,
                        Registration.child_id == child_id,
                        Registration.status != 'cancelled'
                    )
                )
            else:
                query = select(Registration).filter(
                    and_(
                        Registration.event_id == event_id,
                        Registration.parent_id == parent_id,
                        Registration.child_id == None,
                        Registration.status != 'cancelled'
                    )
                )
            result = await session.execute(query)
            return result.scalar_one_or_none() is not None
        except SQLAlchemyError as e:
            logger.error(f"Ошибка is_already_registered: {e}")
            return False

    @classmethod
    async def get_event_registrations_full(cls, session: AsyncSession, event_id: int) -> List[Registration]:
        try:
            result = await session.execute(
                select(Registration)
                .options(
                    selectinload(Registration.parent),
                    selectinload(Registration.child),
                )
                .filter(
                    Registration.event_id == event_id,
                    Registration.status != 'cancelled'
                )
                .order_by(Registration.created_at)
            )
            return list(result.scalars().all())
        except SQLAlchemyError as e:
            logger.error(f"Ошибка get_event_registrations_full: {e}")
            return []

    @classmethod
    async def get_total_stats(cls, session: AsyncSession) -> Dict:
        try:
            total = await session.execute(select(func.count(Registration.id)))
            confirmed = await session.execute(
                select(func.count(Registration.id)).filter(Registration.status == 'confirmed')
            )
            pending = await session.execute(
                select(func.count(Registration.id)).filter(Registration.status == 'pending')
            )
            return {
                'total': total.scalar() or 0,
                'confirmed': confirmed.scalar() or 0,
                'pending': pending.scalar() or 0,
            }
        except SQLAlchemyError as e:
            logger.error(f"Ошибка get_total_stats: {e}")
            return {'total': 0, 'confirmed': 0, 'pending': 0}
