from typing import List
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from bot.dao.models import Event, Registration


def admin_main_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📊 Статистика", callback_data="admin_stats")
    kb.button(text="📅 Управление событиями", callback_data="admin_events")
    kb.button(text="📋 Записи на события", callback_data="admin_registrations")
    kb.button(text="📣 Рассылка", callback_data="admin_broadcast")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(2, 1, 1, 1)
    return kb.as_markup()


def admin_events_kb(events: List[Event]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for event in events:
        icon = "✅" if event.is_active else "❌"
        kb.button(text=f"{icon} {event.title}", callback_data=f"admin_event_{event.id}")
    kb.button(text="➕ Создать событие", callback_data="admin_create_event")
    kb.button(text="◀️ Назад", callback_data="admin_panel")
    kb.adjust(1)
    return kb.as_markup()


def admin_event_detail_kb(event_id: int, is_active: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    toggle_text = "❌ Деактивировать" if is_active else "✅ Активировать"
    kb.button(text=toggle_text, callback_data=f"admin_toggle_event_{event_id}")
    kb.button(text="👥 Список участников", callback_data=f"admin_event_participants_{event_id}")
    kb.button(text="🗑️ Удалить", callback_data=f"admin_delete_event_{event_id}")
    kb.button(text="◀️ К событиям", callback_data="admin_events")
    kb.adjust(1)
    return kb.as_markup()


def admin_registrations_kb(events: List[Event]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for event in events:
        kb.button(text=f"📅 {event.title}", callback_data=f"admin_regs_event_{event.id}")
    kb.button(text="◀️ Назад", callback_data="admin_panel")
    kb.adjust(1)
    return kb.as_markup()


def admin_reg_manage_kb(reg_id: int, current_status: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if current_status != 'confirmed':
        kb.button(text="✅ Подтвердить", callback_data=f"admin_reg_confirm_{reg_id}")
    if current_status != 'waitlist':
        kb.button(text="🕐 Лист ожидания", callback_data=f"admin_reg_waitlist_{reg_id}")
    if current_status != 'cancelled':
        kb.button(text="❌ Отменить", callback_data=f"admin_reg_cancel_{reg_id}")
    kb.button(text="◀️ Назад", callback_data="admin_registrations")
    kb.adjust(1)
    return kb.as_markup()


def confirm_delete_kb(event_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Да, удалить", callback_data=f"admin_confirm_delete_{event_id}")
    kb.button(text="◀️ Отмена", callback_data=f"admin_event_{event_id}")
    kb.adjust(2)
    return kb.as_markup()


def cancel_admin_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отмена", callback_data="admin_panel")
    return kb.as_markup()
