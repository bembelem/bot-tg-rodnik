from typing import List
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder
from bot.config import settings
from bot.dao.models import Event, Child, Registration


def main_user_kb(user_id: int, webapp_url: str = "") -> InlineKeyboardMarkup:
    from aiogram.types import WebAppInfo
    kb = InlineKeyboardBuilder()
    # Кнопка WebApp — если URL задан в settings, показываем её первой
    if webapp_url:
        kb.button(text="📝 Записаться на смену", web_app=WebAppInfo(url=webapp_url))
    kb.button(text="📅 Ближайшие события", callback_data="events_list")
    kb.button(text="👶 Мои дети", callback_data="my_children")
    kb.button(text="📋 Мои записи", callback_data="my_registrations")
    kb.button(text="👤 Мой профиль", callback_data="my_profile")
    kb.button(text="ℹ️ О лагере", callback_data="about")
    if user_id in settings.ADMIN_IDS:
        kb.button(text="⚙️ Панель управления", callback_data="admin_panel")
    if webapp_url:
        kb.adjust(1, 2, 2, 1, 1)
    else:
        kb.adjust(2, 2, 1, 1)
    return kb.as_markup()


def events_kb(events: List[Event]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for event in events:
        status_icon = "✅" if event.is_active else "❌"
        kb.button(text=f"{status_icon} {event.title}", callback_data=f"event_{event.id}")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


def event_detail_kb(event_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✍️ Записаться", callback_data=f"register_event_{event_id}")
    kb.button(text="◀️ К событиям", callback_data="events_list")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


def register_who_kb(event_id: int, children: List[Child]) -> InlineKeyboardMarkup:
    """Выбор: кого записать — ребёнка или кнопка без ребёнка"""
    kb = InlineKeyboardBuilder()
    for child in children:
        kb.button(
            text=f"👶 {child.full_name}",
            callback_data=f"reg_child_{event_id}_{child.id}"
        )
    kb.button(text="👤 Записать себя / другого", callback_data=f"reg_other_{event_id}")
    kb.button(text="➕ Добавить ребёнка", callback_data="add_child")
    kb.button(text="◀️ К событию", callback_data=f"event_{event_id}")
    kb.adjust(1)
    return kb.as_markup()


def children_kb(children: List[Child], back_cb: str = "home") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for child in children:
        kb.button(text=f"👶 {child.full_name}", callback_data=f"child_detail_{child.id}")
    kb.button(text="➕ Добавить ребёнка", callback_data="add_child")
    kb.button(text="◀️ Назад", callback_data=back_cb)
    kb.adjust(1)
    return kb.as_markup()


def child_detail_kb(child_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🗑️ Удалить", callback_data=f"delete_child_{child_id}")
    kb.button(text="◀️ К детям", callback_data="my_children")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(2)
    return kb.as_markup()


def registrations_kb(registrations: List[Registration]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for reg in registrations:
        status_icon = {"pending": "⏳", "confirmed": "✅", "cancelled": "❌", "waitlist": "🕐"}.get(reg.status, "❓")
        name = reg.display_name
        event_name = reg.event.title if reg.event else "Событие"
        kb.button(
            text=f"{status_icon} {event_name} — {name}",
            callback_data=f"reg_detail_{reg.id}"
        )
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


def reg_detail_kb(reg_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отменить запись", callback_data=f"cancel_reg_{reg_id}")
    kb.button(text="◀️ К записям", callback_data="my_registrations")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


def confirm_kb(confirm_cb: str, cancel_cb: str = "home") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Подтвердить", callback_data=confirm_cb)
    kb.button(text="❌ Отмена", callback_data=cancel_cb)
    kb.adjust(2)
    return kb.as_markup()


def back_kb(cb: str = "home") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="◀️ Назад", callback_data=cb)
    return kb.as_markup()


def cancel_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отмена", callback_data="cancel_fsm")
    return kb.as_markup()
