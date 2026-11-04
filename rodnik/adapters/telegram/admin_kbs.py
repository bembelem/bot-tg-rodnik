from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from rodnik.core.models import Event, Registration, RegistrationStatus
from rodnik.core.texts import STATUS_ICONS


def admin_main_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📊 Статистика", callback_data="admin_stats")
    kb.button(text="📅 Управление событиями", callback_data="admin_events")
    kb.button(text="📋 Записи на события", callback_data="admin_registrations")
    kb.button(text="📣 Рассылка", callback_data="admin_broadcast")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(2, 1, 1, 1)
    return kb.as_markup()


def admin_events_kb(events: list[Event]) -> InlineKeyboardMarkup:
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


def admin_registrations_kb(events: list[Event]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for event in events:
        kb.button(text=f"📅 {event.title}", callback_data=f"admin_regs_event_{event.id}")
    kb.button(text="◀️ Назад", callback_data="admin_panel")
    kb.adjust(1)
    return kb.as_markup()


def admin_event_regs_kb(regs: list[Registration]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for reg in regs:
        icon = STATUS_ICONS.get(reg.status, "❓")
        kb.button(
            text=f"{icon} {reg.display_name} ({reg.guardian_phone})",
            callback_data=f"admin_reg_detail_{reg.id}",
        )
    kb.button(text="◀️ Назад", callback_data="admin_registrations")
    kb.adjust(1)
    return kb.as_markup()


def admin_reg_manage_kb(reg: Registration) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if reg.status != RegistrationStatus.CONFIRMED:
        kb.button(text="✅ Подтвердить", callback_data=f"admin_reg_confirmed_{reg.id}")
    if reg.status != RegistrationStatus.WAITLIST:
        kb.button(text="🕐 Лист ожидания", callback_data=f"admin_reg_waitlist_{reg.id}")
    if reg.status != RegistrationStatus.CANCELLED:
        kb.button(text="❌ Отменить", callback_data=f"admin_reg_cancelled_{reg.id}")
    kb.button(text="◀️ Назад", callback_data=f"admin_regs_event_{reg.event_id}")
    kb.adjust(1)
    return kb.as_markup()


def confirm_delete_kb(event_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Да, удалить", callback_data=f"admin_confirm_delete_{event_id}")
    kb.button(text="◀️ Отмена", callback_data=f"admin_event_{event_id}")
    kb.adjust(2)
    return kb.as_markup()


def confirm_kb(confirm_cb: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Да", callback_data=confirm_cb)
    kb.button(text="❌ Отмена", callback_data="admin_panel")
    kb.adjust(2)
    return kb.as_markup()


def cancel_admin_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отмена", callback_data="admin_panel")
    return kb.as_markup()


def back_kb(cb: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="◀️ Назад", callback_data=cb)
    return kb.as_markup()
