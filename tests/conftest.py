import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import rodnik.core.models  # noqa: F401
from rodnik.core.db import Base
from rodnik.core.models import Channel
from rodnik.core.services import accounts, events


@pytest.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as s:
        yield s
    await engine.dispose()


@pytest.fixture
async def account(session):
    p, _ = await accounts.get_or_create(session, Channel.TELEGRAM, "100", first_name="Анна")
    return p


@pytest.fixture
async def event(session):
    return await events.create(session, "Летняя смена", max_participants=2)
