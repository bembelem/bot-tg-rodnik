"""Заявитель: старт, справка, профиль и привязка, мои записи."""

from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.adapters.telegram import kbs, stickers
from rodnik.adapters.telegram.screens import main_menu
from rodnik.config import Settings
from rodnik.core import texts
from rodnik.core.models import Account, Channel, RegistrationStatus
from rodnik.core.services import accounts, content, events, linking, registrations
from rodnik.core.services.linking import CODE_TTL

router = Router(name="user")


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
    await call.message.answer(
        f"👋 <b>{escape(call.from_user.full_name)}</b>, выберите действие:",
        reply_markup=await main_menu(session, account, settings),
    )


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


@router.message(Command("signup"))
async def cmd_signup(message: Message, session: AsyncSession):
    active = await events.list_active(session)
    if not active:
        await message.answer("📅 Пока нет открытых смен.", reply_markup=kbs.home_kb())
        return
    await message.answer("📅 <b>Выберите смену:</b>", reply_markup=kbs.events_kb(active))


# Профиль и привязка мессенджера


@router.callback_query(F.data == "my_profile")
async def page_profile(call: CallbackQuery, session: AsyncSession, account: Account):
    await call.answer()
    linked = {i.channel for i in await accounts.identities_of(session, account.id)}
    channels = "\n".join(
        f"  {label}: {'✅ привязан' if channel in linked else 'не привязан'}"
        for channel, label in texts.CHANNEL_LABELS.items()
    )
    text = (
        "👤 <b>Ваш профиль</b>\n\n"
        f"Имя: {escape(account.full_name)}\n"
        f"Username: @{escape(account.username or '—')}\n"
        f"Телефон: {account.phone or 'не указан'}\n\n"
        f"Мессенджеры:\n{channels}"
    )
    await call.message.edit_text(text, reply_markup=kbs.profile_kb())


@router.callback_query(F.data == "link_create")
async def link_create(call: CallbackQuery, session: AsyncSession, account: Account):
    await call.answer()
    code = await linking.create_code(session, account.id)
    minutes = int(CODE_TTL.total_seconds() // 60)
    await call.message.edit_text(
        escape(texts.link_code(code, minutes)), reply_markup=kbs.back_kb("my_profile")
    )


@router.message(Command("link"))
async def cmd_link(
    message: Message, command: CommandObject, state: FSMContext, session: AsyncSession
):
    await state.clear()
    if not command.args:
        await message.answer(escape(texts.LINK_USAGE), reply_markup=kbs.home_kb())
        return
    result = await linking.redeem_code(
        session, command.args, Channel.TELEGRAM, str(message.from_user.id)
    )
    await message.answer(escape(texts.LINK_RESULTS[result]), reply_markup=kbs.home_kb())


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
