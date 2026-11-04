"""Общие экраны. Ввод пользователя в HTML экранируется через html.escape."""

from html import escape

from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.adapters.telegram import kbs
from rodnik.config import Settings
from rodnik.core import texts
from rodnik.core.models import Account, Event
from rodnik.core.services import accounts, events


async def main_menu(session: AsyncSession, account: Account, settings: Settings):
    is_admin = await accounts.is_admin(session, account.id, settings.admins)
    return kbs.main_kb(is_admin, settings.WEBAPP_URL)


async def show(
    target: Message | CallbackQuery, text: str, kb: InlineKeyboardMarkup | None = None
) -> None:
    """Из кнопки правим текущее сообщение, на текстовый ввод отвечаем новым."""
    if isinstance(target, CallbackQuery):
        await target.message.edit_text(text, reply_markup=kb)
    else:
        await target.answer(text, reply_markup=kb)


WITH_PARENTS = "👨‍👩‍👧 Можно с родителями"


def price_text(event: Event) -> str:
    return f"{event.price} ₽" if event.price > 0 else "Бесплатно"


async def event_card(session: AsyncSession, event: Event) -> str:
    count = await events.participants_count(session, event.id)
    left = await events.slots_left(session, event)
    if left is None:
        spots = "без ограничений"
    elif left == 0:
        spots = "❌ мест нет"
    else:
        spots = f"свободно {left} из {event.max_participants}"
    parents = f"{WITH_PARENTS}\n" if event.with_parents else ""
    return (
        f"📌 <b>{escape(event.title)}</b>\n"
        f"🏷 {texts.EVENT_KINDS[event.kind]}\n"
        f"{parents}\n"
        f"📝 {escape(event.description or 'Описание отсутствует')}\n\n"
        f"📅 Даты: {event.date_range}\n"
        f"👧 Возраст: {event.age_range}\n"
        f"💰 Стоимость: {price_text(event)}\n"
        f"👥 Записалось: {count}, {spots}"
    )
