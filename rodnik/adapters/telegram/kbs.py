"""Клавиатуры заявителя. Карта callback-данных в docs/bot-flow.md."""

from aiogram.types import (
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from rodnik.core.models import Event, Registration
from rodnik.core.texts import EVENT_KINDS, STATUS_ICONS


def main_kb(is_admin: bool, webapp_url: str = "") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if webapp_url:
        kb.button(text="📝 Записаться на смену", web_app=WebAppInfo(url=webapp_url))
    kb.button(text="📅 Ближайшие события", callback_data="events_list")
    kb.button(text="📋 Мои записи", callback_data="my_registrations")
    kb.button(text="ℹ️ О лагере", callback_data="about")
    if is_admin:
        kb.button(text="⚙️ Панель управления", callback_data="admin_panel")
    kb.adjust(1, 1, 2, 1)
    return kb.as_markup()


def about_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📅 Когда смены?", callback_data="faq_shifts")
    kb.button(text="💰 Сколько стоит?", callback_data="faq_prices")
    kb.button(text="🎒 Что входит в стоимость?", callback_data="faq_included")
    kb.button(text="✍️ Как записаться?", callback_data="faq_join")
    kb.button(text="📞 Есть вопросы", callback_data="faq_contacts")
    kb.button(text="🐞 Сообщить об ошибке", callback_data="bug_report")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(2, 1, 1, 1, 1, 1)
    return kb.as_markup()


def faq_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✍️ Хотим записаться", callback_data="signup_choice")
    kb.button(text="◀️ Другие вопросы", callback_data="about")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1, 2)
    return kb.as_markup()


def signup_choice_kb(webapp_url: str = "") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if webapp_url:
        kb.button(text="🌐 Записаться через форму", web_app=WebAppInfo(url=webapp_url))
    kb.button(text="🤖 Записаться через бота", callback_data="events_list")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


def event_label(event: Event) -> str:
    icon = "🏕" if event.is_shift else "🎯"
    label = f"{icon} {EVENT_KINDS[event.kind]}: {event.title}"
    if event.with_parents:
        label += " 👨‍👩‍👧"
    return label


def events_kb(events: list[Event]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for event in events:
        kb.button(text=event_label(event), callback_data=f"event_{event.id}")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


def event_detail_kb(event_id: int, webapp_url: str = "") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if webapp_url:
        kb.button(text="🌐 Записаться через форму", web_app=WebAppInfo(url=webapp_url))
    kb.button(text="🤖 Записаться через бота", callback_data=f"register_event_{event_id}")
    kb.button(text="◀️ К событиям", callback_data="events_list")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


# Заявка


def who_kb(event_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="👨‍👩‍👧 Я родитель", callback_data="reg_who_guardian")
    kb.button(text="🙋 Я сам участник", callback_data="reg_who_participant")
    kb.button(text="◀️ К событию", callback_data=f"event_{event_id}")
    kb.adjust(1)
    return kb.as_markup()


def pick_name_kb(names: list[str]) -> InlineKeyboardMarkup:
    """Дети из прошлых заявок. В callback индекс в списке из FSM."""
    kb = InlineKeyboardBuilder()
    for i, name in enumerate(names):
        kb.button(text=f"👶 {name}", callback_data=f"reg_name_{i}")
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


def companions_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="👤 Только один родитель", callback_data="reg_alone")
    kb.button(text="❌ Отмена", callback_data="cancel_fsm")
    kb.adjust(1)
    return kb.as_markup()


def contact_confirm_kb(shift: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if shift:
        kb.button(text="✅ Верно", callback_data="reg_contact_ok")
        kb.button(text="✏️ Указать другого", callback_data="reg_contact_edit")
    else:
        kb.button(text="✅ Это я", callback_data="reg_contact_ok")
        kb.button(text="✏️ Другие данные", callback_data="reg_contact_edit")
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


def reg_done_kb(event_id: int, shift: bool = True) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if shift:
        kb.button(text="➕ Записать еще одного ребенка", callback_data=f"register_event_{event_id}")
    kb.button(text="📞 Есть вопросы", callback_data="faq_contacts")
    kb.button(text="🏠 На главную", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


# Записи


def cancel_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отмена", callback_data="cancel_fsm")
    return kb.as_markup()


def registrations_kb(regs: list[Registration]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for reg in regs:
        icon = STATUS_ICONS.get(reg.status, "❓")
        kind = EVENT_KINDS[reg.event.kind].lower()
        kb.button(
            text=f"{icon} {reg.display_name}, {kind} «{reg.event.title}»",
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
