import httpx
import pytest
from admin_helpers import LOGIN, make_settings
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import rodnik.core.models  # noqa: F401
from rodnik.admin import mount
from rodnik.core.db import Base


@pytest.fixture
async def session_maker():
    # одна база в памяти на приложение и проверки теста
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def db(session_maker):
    async with session_maker() as s:
        yield s


def client_for(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.fixture
async def anonymous(session_maker):
    app = FastAPI()
    mount(app, session_maker, make_settings())
    async with client_for(app) as client:
        yield client


@pytest.fixture
async def admin(anonymous):
    response = await anonymous.post("/admin/login", data=LOGIN)
    assert response.status_code == 302
    return anonymous
