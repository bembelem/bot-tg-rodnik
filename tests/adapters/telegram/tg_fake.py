"""Прогон апдейтов через настоящий Dispatcher без сети: запросы к Bot API записываются."""

from datetime import datetime
from itertools import count

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import EditMessageText, SendMessage, TelegramMethod
from aiogram.types import CallbackQuery, Chat, Contact, Message, Update, User

BOT_ID = 42


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[TelegramMethod] = []

    async def make_request(self, bot, method, timeout=None):  # noqa: ASYNC109 сигнатура aiogram
        self.requests.append(method)
        if isinstance(method, SendMessage | EditMessageText):
            return Message(
                message_id=1,
                date=datetime.now(),
                chat=Chat(id=int(method.chat_id or 0), type="private"),
                text=method.text,
            )
        return True

    async def close(self) -> None:
        pass

    async def stream_content(self, *args, **kwargs):
        yield b""


class TgUser:
    """Пользователь Telegram, который пишет боту и нажимает кнопки."""

    _ids = count(1)

    def __init__(self, dp, user_id: int, first_name: str = "Анна"):
        self.session = FakeSession()
        self.bot = Bot(f"{BOT_ID}:TEST", session=self.session)
        self.dp = dp
        self.user = User(id=user_id, is_bot=False, first_name=first_name)
        self.chat = Chat(id=user_id, type="private")

    def _message(self, **fields) -> Message:
        return Message(message_id=next(self._ids), date=datetime.now(), chat=self.chat, **fields)

    async def _feed(self, **update) -> list[TelegramMethod]:
        start = len(self.session.requests)
        await self.dp.feed_update(self.bot, Update(update_id=next(self._ids), **update))
        return self.session.requests[start:]

    async def send(self, text: str) -> list[TelegramMethod]:
        return await self._feed(message=self._message(from_user=self.user, text=text))

    async def share_contact(self, phone: str) -> list[TelegramMethod]:
        contact = Contact(phone_number=phone, first_name="Анна", user_id=self.user.id)
        return await self._feed(message=self._message(from_user=self.user, contact=contact))

    async def click(self, data: str) -> list[TelegramMethod]:
        call = CallbackQuery(
            id=str(next(self._ids)),
            from_user=self.user,
            chat_instance="1",
            data=data,
            message=self._message(text="экран"),
        )
        return await self._feed(callback_query=call)


def texts_of(requests: list[TelegramMethod]) -> str:
    return "\n".join(r.text for r in requests if isinstance(r, SendMessage | EditMessageText))


def buttons_of(requests: list[TelegramMethod]) -> list[str]:
    """callback_data всех inline-кнопок в ответах."""
    result = []
    for r in requests:
        markup = getattr(r, "reply_markup", None)
        for row in getattr(markup, "inline_keyboard", None) or []:
            result += [b.callback_data for b in row if b.callback_data]
    return result


def labels_of(requests: list[TelegramMethod]) -> list[str]:
    """Тексты всех inline-кнопок в ответах."""
    result = []
    for r in requests:
        markup = getattr(r, "reply_markup", None)
        for row in getattr(markup, "inline_keyboard", None) or []:
            result += [b.text for b in row]
    return result
