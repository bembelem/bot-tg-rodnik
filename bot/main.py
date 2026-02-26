"""
Точка входа: запускает бота (aiogram polling) и FastAPI (uvicorn) одновременно
через asyncio.gather().
"""
import asyncio

import uvicorn
from aiogram.types import BotCommand, BotCommandScopeDefault
from loguru import logger

from bot.config import bot, admins, dp
from bot.dao.database_middleware import DatabaseMiddlewareWithoutCommit, DatabaseMiddlewareWithCommit
from bot.admin.admin import admin_router
from bot.user.user_router import user_router
from bot.user.catalog_router import catalog_router


async def set_commands():
    commands = [BotCommand(command='start', description='Главное меню')]
    await bot.set_my_commands(commands, BotCommandScopeDefault())


async def start_bot():
    await set_commands()
    for admin_id in admins:
        try:
            await bot.send_message(admin_id, '🏕️ Бот лагеря «Родник» запущен! 🥳')
        except Exception:
            pass
    logger.info("Бот успешно запущен.")


async def stop_bot():
    for admin_id in admins:
        try:
            await bot.send_message(admin_id, '🏕️ Бот лагеря «Родник» остановлен 😔')
        except Exception:
            pass
    logger.error("Бот остановлен!")


def build_dispatcher():
    dp.update.middleware.register(DatabaseMiddlewareWithoutCommit())
    dp.update.middleware.register(DatabaseMiddlewareWithCommit())
    dp.include_router(catalog_router)
    dp.include_router(user_router)
    dp.include_router(admin_router)
    dp.startup.register(start_bot)
    dp.shutdown.register(stop_bot)
    return dp


async def run_bot():
    build_dispatcher()
    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


async def run_api():
    """Запускает FastAPI через uvicorn программно (не блокирует event loop)."""
    from api.app import app
    config = uvicorn.Config(
        app=app,
        host="0.0.0.0",
        port=8000,
        loop="asyncio",
        log_level="warning",
    )
    server = uvicorn.Server(config)
    await server.serve()


async def main():
    # Запускаем бота и API-сервер параллельно
    await asyncio.gather(
        run_bot(),
        run_api(),
    )


if __name__ == "__main__":
    asyncio.run(main())
