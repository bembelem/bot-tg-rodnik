"""Клавиатуры заявителя. Карта callback-данных в docs/bot-flow.md."""

from aiogram.types import (
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from rodnik.core.models import Child, Event, Registration
from rodnik.core.texts import STATUS_ICONS


def main_kb(is_admin: bool, webapp_url: str = "") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if webapp_url:
        kb.button(text="📝 Записаться на смену", web_app=WebAppInfo(url=webapp_url))
    kb.button(text="📅 Ближайшие события", callback_data="events_list")
    kb.button(text="👶 Мои дети", callback_data="my_children")
    kb.button(text="📋 Мои записи", callback_data="my_registrations")
    kb.button(text="👤 Мой профиль", callback_data="my_profile")
    kb.button(text="ℹ️ О лагере", callback_data="about")
    if is_admin:
        kb.button(text="⚙️ Панель управления", callback_data="admin_panel")
    if webapp_url:
        kb.adjust(1, 2, 2, 1, 1)
    else:
        kb.adjust(2, 2, 1, 1)
    return kb.as_markup()


def about_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📅 Когда смены?", callback_data="faq_shifts")
    kb.button(text="💰 Сколько стоит?", callback_data="faq_prices")
    kb.button(text="🎒 Что входит в стоимость?", callback_data="faq_included")
    kb.button(text="✍️ Как записаться?", callback_data="faq_join")
    kb.button(text="📞 Есть вопросы", callback_data="faq_contacts")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(2, 1, 1, 1, 1)
    return kb.as_markup()


def faq_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✍️ Хотим записаться", callback_data="events_list")
    kb.button(text="◀️ Другие вопросы", callback_data="about")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1, 2)
    return kb.as_markup()


def events_kb(events: list[Event]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for event in events:
        kb.button(text=f"📌 {event.title}", callback_data=f"event_{event.id}")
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


# Заявка


def who_kb(event_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="👶 Своего ребенка", callback_data="reg_who_guardian")
    kb.button(text="🙋 Себя", callback_data="reg_who_participant")
    kb.button(text="👤 Другого человека", callback_data="reg_who_other")
    kb.button(text="◀️ К событию", callback_data=f"event_{event_id}")
    kb.adjust(1)
    return kb.as_markup()


def pick_child_kb(children: list[Child]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for child in children:
        kb.button(text=f"👶 {child.full_name}", callback_data=f"reg_child_{child.id}")
    kb.button(text="✍️ Ввести имя вручную", callback_data="reg_manual")
    kb.button(text="❌ Отмена", callback_data="cancel_fsm")
    kb.adjust(1)
    return kb.as_markup()


def been_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Да", callback_data="reg_been_yes")
    kb.button(text="Нет, впервые", callback_data="reg_been_no")
    kb.button(text="❌ Отмена", callback_data="cancel_fsm")
    kb.adjust(2, 1)
    return kb.as_markup()


def guardian_confirm_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Верно", callback_data="reg_guardian_ok")
    kb.button(text="✏️ Изменить", callback_data="reg_guardian_edit")
    kb.button(text="❌ Отмена", callback_data="cancel_fsm")
    kb.adjust(2, 1)
    return kb.as_markup()


def guardian_self_kb(name: str | None) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if name:
        kb.button(text=f"🙋 Это я: {name}", callback_data="reg_guardian_self")
    kb.button(text="❌ Отмена", callback_data="cancel_fsm")
    kb.adjust(1)
    return kb.as_markup()


def share_phone_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Отправить мой номер", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def consent_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Согласен, отправить заявку", callback_data="reg_consent")
    kb.button(text="❌ Отмена", callback_data="cancel_fsm")
    kb.adjust(1)
    return kb.as_markup()


def reg_done_kb(event_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Записать еще одного ребенка", callback_data=f"register_event_{event_id}")
    kb.button(text="📞 Есть вопросы", callback_data="faq_contacts")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


# Профиль, дети, записи


def profile_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🔗 Привязать другой мессенджер", callback_data="link_create")
    kb.button(text="👶 Мои дети", callback_data="my_children")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1, 2)
    return kb.as_markup()


def children_kb(children: list[Child]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for child in children:
        kb.button(text=f"👶 {child.full_name}", callback_data=f"child_detail_{child.id}")
    kb.button(text="➕ Добавить ребенка", callback_data="add_child")
    kb.button(text="◀️ Назад", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


def child_detail_kb(child_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🗑️ Удалить", callback_data=f"delete_child_{child_id}")
    kb.button(text="◀️ К детям", callback_data="my_children")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(2)
    return kb.as_markup()


def registrations_kb(regs: list[Registration]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for reg in regs:
        icon = STATUS_ICONS.get(reg.status, "❓")
        kb.button(
            text=f"{icon} {reg.event.title} — {reg.display_name}",
            callback_data=f"reg_detail_{reg.id}",
        )
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


def reg_detail_kb(reg_id: int, can_cancel: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if can_cancel:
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


def home_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🏠 На главную", callback_data="home")
    return kb.as_markup()


def cancel_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отмена", callback_data="cancel_fsm")
    return kb.as_markup()
