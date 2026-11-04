"""rodnik.main собирает WebApp, админку и health на одном сервере."""

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from rodnik.config import Settings
from rodnik.main import create_api


def make_settings(**overrides) -> Settings:
    base = {"BOT_TOKEN": "", "ADMIN_PANEL_USER": "", "ADMIN_PANEL_PASSWORD": ""}
    base.update(overrides)
    return Settings(_env_file=None, **base)


async def get(app, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path)


async def test_api_has_webapp_and_health():
    engine = create_async_engine("sqlite+aiosqlite://")
    app = create_api(async_sessionmaker(engine), make_settings())

    assert (await get(app, "/health")).json() == {"status": "ok"}
    assert (await get(app, "/admin/")).status_code == 404
    await engine.dispose()


async def test_admin_is_mounted_when_configured():
    engine = create_async_engine("sqlite+aiosqlite://")
    settings = make_settings(
        ADMIN_PANEL_USER="admin", ADMIN_PANEL_PASSWORD="test-pass", ADMIN_PANEL_SECRET="s" * 32
    )
    app = create_api(async_sessionmaker(engine), settings)

    response = await get(app, "/admin/")

    # без входа админка отправляет на страницу логина
    assert response.status_code in (302, 303, 307)
    assert "/admin/login" in response.headers["location"]
    await engine.dispose()
