"""Запуск всего в одном процессе: миграции, Telegram, MAX, WebApp с админкой, уведомления,
выгрузка в Google Таблицу."""

import asyncio
import os
import sqlite3
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from loguru import logger
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from rodnik import admin
from rodnik.adapters.max.bot import MaxMessenger
from rodnik.adapters.max.bot import run as run_max
from rodnik.adapters.max.client import MaxClient
from rodnik.adapters.telegram.bot import create_bot, create_dispatcher
from rodnik.adapters.telegram.bot import run as run_telegram
from rodnik.adapters.telegram.messenger import TelegramMessenger
from rodnik.api.app import create_app
from rodnik.config import ROOT, Settings
from rodnik.core import delivery
from rodnik.core.db import make_session_maker
from rodnik.core.models import Channel
from rodnik.media import uploads_dir
from rodnik.metrics import report_forever
from rodnik.sheets import sync as sheets_sync

INITIAL_REVISION = "a1b2c3d4e5f6"


def migrate(db_url: str) -> None:
    # migrations/env.py берет адрес базы из окружения
    os.environ["DB_URL"] = db_url
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    url = make_url(db_url)
    if url.get_backend_name() == "sqlite" and url.database:
        db = Path(url.database)
        db.parent.mkdir(parents=True, exist_ok=True)
        if _created_without_alembic(db):
            # старая база main, созданная без alembic: таблицы есть, версии нет
            command.stamp(cfg, INITIAL_REVISION)
    command.upgrade(cfg, "head")


def _created_without_alembic(db: Path) -> bool:
    if not db.exists():
        return False
    with sqlite3.connect(db) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return "parents" in tables and "alembic_version" not in tables


def create_api(
    session_maker: async_sessionmaker[AsyncSession], settings: Settings, telegram_bot=None
) -> FastAPI:
    """WebApp с формой записи и веб-админка /admin на одном сервере."""
    app = create_app(session_maker, settings, telegram_bot)
    admin.mount(app, session_maker, settings)

    @app.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


async def run_api(app: FastAPI) -> None:
    # за прокси (Caddy, Amvera) схему https берем из X-Forwarded-Proto, иначе ссылки будут http
    config = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=8000,
        log_level="warning",
        proxy_headers=True,
        forwarded_allow_ips="*",
    )
    await uvicorn.Server(config).serve()


async def main(settings: Settings) -> None:
    session_maker = make_session_maker(settings.DB_URL)
    bot = create_bot(settings)
    dp = create_dispatcher(settings, session_maker)
    messengers: dict[str, delivery.Messenger] = {Channel.TELEGRAM: TelegramMessenger(bot)}
    tasks = [run_telegram(bot, dp), run_api(create_api(session_maker, settings, bot))]

    max_client = None
    if settings.MAX_BOT_TOKEN:
        max_client = MaxClient(settings.MAX_BOT_TOKEN)
        messengers[Channel.MAX] = MaxMessenger(max_client)
        tasks.append(run_max(settings, session_maker, max_client))
    else:
        logger.warning("MAX-бот не запущен: задайте MAX_BOT_TOKEN")

    sheets_task = sheets_sync.make_task(settings, session_maker)
    if sheets_task is not None:
        tasks.append(sheets_task)

    tasks.append(delivery.run_forever(session_maker, messengers))
    tasks.append(report_forever())
    try:
        await asyncio.gather(*tasks)
    finally:
        if max_client is not None:
            await max_client.close()


def run() -> None:
    """Точка входа: python3 main.py в корне или python3 -m rodnik.main."""
    settings = Settings()
    logger.add(
        ROOT / "data" / "log.txt",
        format=settings.FORMAT_LOG,
        level="INFO",
        rotation=settings.LOG_ROTATION,
    )
    # на Amvera база и загрузки должны лежать на постоянном диске /data
    db = make_url(settings.DB_URL).database
    logger.info(f"База: {Path(db).resolve() if db else settings.DB_URL}")
    logger.info(f"Загрузки: {uploads_dir(settings).resolve()}")
    migrate(settings.DB_URL)
    asyncio.run(main(settings))


if __name__ == "__main__":
    run()
