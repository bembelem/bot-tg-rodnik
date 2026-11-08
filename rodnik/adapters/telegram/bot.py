from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, BotCommandScopeDefault
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from rodnik.adapters.telegram import admin, catalog, user
from rodnik.adapters.telegram.middleware import SessionMiddleware, TimingMiddleware
from rodnik.config import Settings

COMMANDS = [
    BotCommand(command="start", description="Главное меню"),
    BotCommand(command="session", description="Когда смены"),
    BotCommand(command="price", description="Сколько стоит"),
    BotCommand(command="signup", description="Записаться"),
    BotCommand(command="link", description="Привязать другой мессенджер по коду"),
]


def create_bot(settings: Settings) -> Bot:
    session = AiohttpSession(proxy=settings.TELEGRAM_PROXY or None)
    return Bot(
        settings.BOT_TOKEN,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def create_dispatcher(
    settings: Settings, session_maker: async_sessionmaker[AsyncSession]
) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage(), settings=settings)
    dp.update.outer_middleware(TimingMiddleware())
    dp.update.middleware(SessionMiddleware(session_maker))
    # fallback последним: ловит только то, что не разобрали остальные
    dp.include_routers(user.router, catalog.router, admin.router, user.fallback_router)
    return dp


async def run(bot: Bot, dp: Dispatcher) -> None:
    try:
        await bot.set_my_commands(COMMANDS, BotCommandScopeDefault())
        await bot.delete_webhook(drop_pending_updates=True)
    except Exception as e:
        # Telegram недоступен: не роняем остальной процесс, polling переподключится сам
        logger.warning(f"Telegram не ответил при старте: {e!r}")
    logger.info("Telegram-бот запущен")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    except TelegramUnauthorizedError:
        # неверный токен: остальное (MAX, форма, админка) продолжает работать
        logger.error("Telegram-бот остановлен: неверный BOT_TOKEN")
    finally:
        await bot.session.close()
