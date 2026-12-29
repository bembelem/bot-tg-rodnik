"""Заявитель: старт, справка, мои записи, сообщения об ошибках."""

from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.adapters.telegram import kbs, stickers
from rodnik.adapters.telegram.screens import main_menu
from rodnik.config import Settings
from rodnik.core import texts
from rodnik.core.models import Account, RegistrationStatus
from rodnik.core.services import bug_reports, content, events, registrations

router = Router(name="user")


class BugReportForm(StatesGroup):
    waiting_text = State()


# Старт и главное меню


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    account: Account,
    account_created: bool,
    settings: Settings,
):
    await state.clear()
    name = escape(message.from_user.full_name)
    if account_created:
        text = (
            "🎉 <b>Добро пожаловать в лагерь «Родник»!</b>\n\n"
            f"Привет, {name}! Я Лесовичок, талисман лагеря. "
            "Расскажу о сменах и помогу записаться.\nВыберите действие ниже 👇"
        )
    else:
        text = f"👋 <b>С возвращением, {name}!</b>\n\nВыберите действие 👇"
    if account_created:
        await stickers.send(message, stickers.WELCOME)
    await message.answer(text, reply_markup=await main_menu(session, account, settings))


@router.callback_query(F.data == "home")
async def page_home(
    call: CallbackQuery, state: FSMContext, session: AsyncSession, account: Account, settings
):
    await state.clear()
    await call.answer()
    text = f"👋 <b>{escape(call.from_user.full_name)}</b>, выберите действие:"
    markup = await main_menu(session, account, settings)
    try:
        await call.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        await call.message.answer(text, reply_markup=markup)


@router.callback_query(F.data == "cancel_fsm")
async def cancel_fsm(
    call: CallbackQuery, state: FSMContext, session: AsyncSession, account: Account, settings
):
    await state.clear()
    await call.answer("Отменено")
    await call.message.edit_text(
        "Действие отменено. Выберите раздел:",
        reply_markup=await main_menu(session, account, settings),
    )


# О лагере и частые вопросы

FAQ = {
    "faq_shifts": "shifts",
    "faq_prices": "prices",
    "faq_included": "included",
    "faq_join": "how_to_join",
    "faq_contacts": "contacts",
}


@router.callback_query(F.data == "about")
async def page_about(call: CallbackQuery, session: AsyncSession):
    await call.answer()
    await call.message.edit_text(
        escape(await content.get(session, "about")), reply_markup=kbs.about_kb()
    )


@router.callback_query(F.data.in_(FAQ))
async def page_faq(call: CallbackQuery, session: AsyncSession):
    await call.answer()
    await call.message.edit_text(
        escape(await content.get(session, FAQ[call.data])), reply_markup=kbs.faq_kb()
    )


# команды из BotMan: /session, /price, /signup
@router.message(Command("session"))
async def cmd_session(message: Message, session: AsyncSession):
    await message.answer(escape(await content.get(session, "shifts")), reply_markup=kbs.faq_kb())


@router.message(Command("price"))
async def cmd_price(message: Message, session: AsyncSession):
    await message.answer(escape(await content.get(session, "prices")), reply_markup=kbs.faq_kb())


@router.callback_query(F.data == "signup_choice")
async def page_signup_choice(call: CallbackQuery, session: AsyncSession, settings: Settings):
    await call.answer()
    if settings.WEBAPP_URL:
        await call.message.edit_text(
            "✍️ <b>Как удобнее записаться?</b>\n\nВыберите способ записи:",
            reply_markup=kbs.signup_choice_kb(settings.WEBAPP_URL),
        )
        return
    active = await events.list_active(session)
    if not active:
        await call.message.edit_text("📅 Пока нет открытых смен.", reply_markup=kbs.home_kb())
        return
    await call.message.edit_text("📅 <b>Выберите смену:</b>", reply_markup=kbs.events_kb(active))


@router.message(Command("signup"))
async def cmd_signup(message: Message, session: AsyncSession, settings: Settings):
    if settings.WEBAPP_URL:
        await message.answer(
            "✍️ <b>Как удобнее записаться?</b>\n\nВыберите способ записи:",
            reply_markup=kbs.signup_choice_kb(settings.WEBAPP_URL),
        )
        return
    active = await events.list_active(session)
    if not active:
        await message.answer("📅 Пока нет открытых смен.", reply_markup=kbs.home_kb())
        return
    await message.answer("📅 <b>Выберите смену:</b>", reply_markup=kbs.events_kb(active))


# Сообщить об ошибке


@router.callback_query(F.data == "bug_report")
async def start_bug_report(call: CallbackQuery, state: FSMContext):
    await state.set_state(BugReportForm.waiting_text)
    await call.answer()
    await call.message.edit_text(
        "🐞 <b>Сообщить об ошибке</b>\n\nОпишите, что пошло не так:",
        reply_markup=kbs.cancel_kb(),
    )


@router.message(Command("bug"))
async def cmd_bug(message: Message, state: FSMContext):
    await state.set_state(BugReportForm.waiting_text)
    await message.answer(
        "🐞 <b>Сообщить об ошибке</b>\n\nОпишите, что пошло не так:",
        reply_markup=kbs.cancel_kb(),
    )


@router.message(BugReportForm.waiting_text, F.text)
async def receive_bug_report(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    account: Account,
    settings: Settings,
):
    text = (message.text or "").strip()
    if len(text) < 5:
        await message.answer(
            "Опишите проблему чуть подробнее (хотя бы 5 символов).",
            reply_markup=kbs.cancel_kb(),
        )
        return
    await state.clear()
    username = f" (@{message.from_user.username})" if message.from_user.username else ""
    author = f"{message.from_user.full_name}{username}, TG #{message.from_user.id}"
    await bug_reports.submit(
        session, settings, source="Telegram", author=author, message=text
    )
    await message.answer(
        "✅ Спасибо! Сообщение об ошибке отправлено, мы скоро разберёмся.",
        reply_markup=await main_menu(session, account, settings),
    )


# Мои записи


@router.callback_query(F.data == "my_registrations")
async def page_my_registrations(call: CallbackQuery, session: AsyncSession, account: Account):
    await call.answer()
    regs = await registrations.list_for_account(session, account.id)
    if not regs:
        await call.message.edit_text(
            "📋 <b>У вас нет активных записей.</b>\n\n"
            "Откройте «Ближайшие события», чтобы записаться.",
            reply_markup=kbs.back_kb("home"),
        )
        return
    await call.message.edit_text(
        f"📋 <b>Ваши записи ({len(regs)}):</b>", reply_markup=kbs.registrations_kb(regs)
    )


@router.callback_query(F.data.regexp(r"^reg_detail_(\d+)$").as_("m"))
async def page_reg_detail(call: CallbackQuery, m, session: AsyncSession, account: Account):
    reg = await registrations.get_for_account(session, account.id, int(m[1]))
    if reg is None:
        await call.answer("Запись не найдена", show_alert=True)
        return
    await call.answer()
    contact_label = "🧑 Родитель" if reg.event.is_shift else "📞 Контакт"
    companions = reg.companions
    going = f"👨‍👩‍👧 Едут с ребенком: {escape(', '.join(companions))}\n" if companions else ""
    text = (
        f"📝 <b>Запись #{reg.id}</b>\n\n"
        f"📅 {texts.EVENT_KINDS[reg.event.kind]}: {escape(reg.event.title)}\n"
        f"👤 Участник: {escape(reg.display_name)}\n"
        f"📍 Статус: {texts.STATUS_LABELS.get(reg.status, reg.status)}\n"
        f"{contact_label}: {escape(reg.guardian_name)}, {reg.guardian_phone}\n"
        f"{going}"
        f"🗓️ Дата заявки: {reg.created_at:%d.%m.%Y %H:%M}"
    )
    can_cancel = reg.status != RegistrationStatus.CANCELLED
    await call.message.edit_text(text, reply_markup=kbs.reg_detail_kb(reg.id, can_cancel))


@router.callback_query(F.data.regexp(r"^cancel_reg_(\d+)$").as_("m"))
async def cancel_registration(call: CallbackQuery, m, session: AsyncSession, account: Account):
    if not await registrations.cancel_own(session, account.id, int(m[1])):
        await call.answer("Запись не найдена", show_alert=True)
        return
    await call.answer("✅ Запись отменена")
    await call.message.edit_text(
        "Запись отменена, место освобождено.", reply_markup=kbs.back_kb("my_registrations")
    )


# Сообщение вне сценария: подсказка с меню. Подключается последним роутером.
fallback_router = Router(name="fallback")


@fallback_router.message()
async def unknown_message(
    message: Message, state: FSMContext, session: AsyncSession, account: Account, settings
):
    if await state.get_state() is not None:
        await message.answer("Ответьте, пожалуйста, текстом или нажмите «Отмена».")
        return
    await message.answer(
        "Я понимаю кнопки меню 👇", reply_markup=await main_menu(session, account, settings)
    )
