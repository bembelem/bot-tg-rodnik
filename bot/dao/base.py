from typing import List, TypeVar, Generic, Optional
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.future import select
from sqlalchemy import update as sqlalchemy_update, delete as sqlalchemy_delete, func
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession
from bot.dao.database import Base

T = TypeVar("T", bound=Base)


class BaseDAO(Generic[T]):
    model: type[T]

    @classmethod
    async def find_one_or_none_by_id(cls, data_id: int, session: AsyncSession) -> Optional[T]:
        try:
            query = select(cls.model).filter_by(id=data_id)
            result = await session.execute(query)
            return result.scalar_one_or_none()
        except SQLAlchemyError as e:
            logger.error(f"Ошибка поиска {cls.model.__name__} по id={data_id}: {e}")
            raise

    @classmethod
    async def find_one_or_none(cls, session: AsyncSession, filters: BaseModel) -> Optional[T]:
        filter_dict = filters.model_dump(exclude_unset=True)
        try:
            query = select(cls.model).filter_by(**filter_dict)
            result = await session.execute(query)
            return result.scalar_one_or_none()
        except SQLAlchemyError as e:
            logger.error(f"Ошибка поиска {cls.model.__name__}: {e}")
            raise

    @classmethod
    async def find_all(cls, session: AsyncSession, filters: Optional[BaseModel] = None) -> List[T]:
        filter_dict = filters.model_dump(exclude_unset=True) if filters else {}
        try:
            query = select(cls.model).filter_by(**filter_dict)
            result = await session.execute(query)
            return list(result.scalars().all())
        except SQLAlchemyError as e:
            logger.error(f"Ошибка поиска всех {cls.model.__name__}: {e}")
            raise

    @classmethod
    async def add(cls, session: AsyncSession, values: BaseModel) -> T:
        values_dict = values.model_dump(exclude_unset=True)
        new_instance = cls.model(**values_dict)
        session.add(new_instance)
        try:
            await session.flush()
            logger.info(f"Добавлена запись {cls.model.__name__} id={new_instance.id}")
            return new_instance
        except SQLAlchemyError as e:
            await session.rollback()
            logger.error(f"Ошибка добавления {cls.model.__name__}: {e}")
            raise

    @classmethod
    async def delete(cls, session: AsyncSession, filters: BaseModel) -> int:
        filter_dict = filters.model_dump(exclude_unset=True)
        if not filter_dict:
            raise ValueError("Нужен хотя бы один фильтр для удаления.")
        query = sqlalchemy_delete(cls.model).filter_by(**filter_dict)
        try:
            result = await session.execute(query)
            await session.flush()
            return result.rowcount
        except SQLAlchemyError as e:
            await session.rollback()
            logger.error(f"Ошибка удаления {cls.model.__name__}: {e}")
            raise

    @classmethod
    async def count(cls, session: AsyncSession, filters: Optional[BaseModel] = None) -> int:
        filter_dict = filters.model_dump(exclude_unset=True) if filters else {}
        try:
            query = select(func.count(cls.model.id)).filter_by(**filter_dict)
            result = await session.execute(query)
            return result.scalar() or 0
        except SQLAlchemyError as e:
            logger.error(f"Ошибка подсчёта {cls.model.__name__}: {e}")
            raise

    @classmethod
    async def update(cls, session: AsyncSession, filters: BaseModel, values: BaseModel) -> int:
        filter_dict = filters.model_dump(exclude_unset=True)
        values_dict = values.model_dump(exclude_unset=True)
        if not filter_dict:
            raise ValueError("Нужен хотя бы один фильтр для обновления.")
        query = sqlalchemy_update(cls.model).filter_by(**filter_dict).values(**values_dict)
        try:
            result = await session.execute(query)
            await session.flush()
            return result.rowcount
        except SQLAlchemyError as e:
            await session.rollback()
            logger.error(f"Ошибка обновления {cls.model.__name__}: {e}")
            raise
