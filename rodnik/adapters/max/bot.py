"""Запуск MAX-бота: long polling, обработка апдейтов, отправка уведомлений."""

import asyncio

from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from rodnik.adapters.max.client import MaxApiError, MaxClient
from rodnik.adapters.max.handlers import Ctx, Handlers
from rodnik.adapters.max.keyboards import Screen
from rodnik.adapters.max.updates import Incoming, Kind, parse
from rodnik.config import Settings
from rodnik.core.models import Channel
from rodnik.core.services import accounts
from rodnik.metrics import TIMINGS


class MaxMessenger:
    """Отправка очереди deliveries в MAX (core.delivery.Messenger)."""

    def __init__(self, client: MaxClient) -> None:
        self.client = client

    async def send_text(self, external_id: str, text: str) -> None:
        await self.client.send_message(external_id, {"text": text[:4000]})


class MaxBot:
    def __init__(
        self,
        client: MaxClient,
        settings: Settings,
        session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        self.client = client
        self.settings = settings
        self.session_maker = session_maker
        self.handlers = Handlers()

    async def process(self, inc: Incoming) -> Screen:
        async with self.session_maker() as session:
            if inc.kind == Kind.TEXT and inc.text.split(maxsplit=1)[:1] == ["/link"]:
                screen = await self.handlers.link(session, inc)
            else:
                account, created = await accounts.get_or_create(
                    session,
                    Channel.MAX,
                    str(inc.user.user_id),
                    username=inc.user.username,
                    first_name=inc.user.first_name,
                    last_name=inc.user.last_name,
                )
                ctx = Ctx(
                    session=session,
                    account=account,
                    inc=inc,
                    created=created,
                    admins=self.settings.admins,
                    webapp_url=self.settings.WEBAPP_URL,
                    admin_url=self.settings.admin_url,
                )
                screen = await self.handlers.handle(ctx)
            await session.commit()
        await self.reply(inc, screen)
        return screen

    async def reply(self, inc: Incoming, screen: Screen) -> None:
        """На кнопку меняем экран в том же сообщении, на текст отвечаем новым."""
        if screen.sticker_code:
            await self.client.send_message(inc.user.user_id, screen.sticker_body())
        if inc.kind == Kind.CALLBACK and inc.callback_id:
            try:
                await self.client.answer_callback(inc.callback_id, screen.body())
                return
            except MaxApiError as e:
                # например, исходное сообщение уже удалено
                logger.warning(f"MAX answer не прошел, шлем новое сообщение: {e}")
        await self.client.send_message(inc.user.user_id, screen.body())

    async def handle_update(self, update: dict) -> None:
        inc = parse(update)
        if inc is None:
            return
        if inc.sticker_code:
            logger.info(f"MAX sticker received: {inc.sticker_code}")
        try:
            with TIMINGS.measure(Channel.MAX, inc.kind):
                await self.process(inc)
        except Exception:
            logger.exception(f"Ошибка обработки апдейта MAX от {inc.user.user_id}")

    async def poll(self) -> None:
        marker: int | None = None
        while True:
            try:
                data = await self.client.get_updates(marker)
            except Exception as e:
                logger.warning(f"MAX polling: {e}")
                await asyncio.sleep(5)
                continue
            marker = data.get("marker", marker)
            for update in data.get("updates", []):
                await self.handle_update(update)


async def run(
    settings: Settings,
    session_maker: async_sessionmaker[AsyncSession],
    client: MaxClient | None = None,
) -> None:
    """Бот MAX до остановки. Очередь уведомлений сюда не входит: см. MaxMessenger.

    Переданный client общий с MaxMessenger, его закрывает вызывающий.
    """
    own = client is None
    client = client or MaxClient(settings.MAX_BOT_TOKEN)
    try:
        try:
            me = await client.get_me()
            logger.info(f"MAX бот запущен: {me.get('username') or me.get('first_name')}")
        except Exception as e:
            # MAX недоступен: не роняем остальной процесс, poll переподключится сам
            logger.warning(f"MAX не ответил при старте: {e!r}")
        await MaxBot(client, settings, session_maker).poll()
    finally:
        if own:
            await client.close()
