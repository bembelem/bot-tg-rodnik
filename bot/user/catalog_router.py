from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import Message, CallbackQuery
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import bot, settings
from bot.dao.dao import ParentDAO, EventDAO, RegistrationDAO
from bot.user.kbs import (
    events_kb, event_detail_kb, register_who_kb, main_user_kb,
    back_kb, cancel_kb, confirm_kb
)
from bot.user.schemas import TelegramIDFilter, RegistrationCreate

catalog_router = Router()


# ─────────────────────────────────────────────────────────────────────────────
# FSM для регистрации "другого" участника (не ребёнок из профиля)
# ─────────────────────────────────────────────────────────────────────────────
class RegisterOther(StatesGroup):
    participant_name = State()
    confirm = State()


# ─────────────────────────────────────────────────────────────────────────────
# Список событий
# ─────────────────────────────────────────────────────────────────────────────
@catalog_router.callback_query(F.data == "events_list")
async def page_events_list(call: CallbackQuery, session_without_commit: AsyncSession):
    await call.answer("Загрузка событий...")
    events = await EventDAO.get_active_events(session=session_without_commit)
    if not events:
        await call.message.edit_text(
            "📅 <b>Пока нет активных событий.</b>\n\nЗаходите позже!",
            reply_markup=back_kb("home")
        )
        return
    await call.message.edit_text(
        f"📅 <b>Ближайшие события ({len(events)}):</b>\n\nВыберите событие для подробностей:",
        reply_markup=events_kb(events)
    )


@catalog_router.callback_query(F.data.startswith("event_"))
async def page_event_detail(call: CallbackQuery, session_without_commit: AsyncSession):
    event_id = int(call.data.split("_")[-1])
    event = await EventDAO.find_one_or_none_by_id(data_id=event_id, session=session_without_commit)
    if not event:
        await call.answer("Событие не найдено", show_alert=True)
        return

    count = await EventDAO.get_participants_count(session=session_without_commit, event_id=event_id)
    spots = "∞"
    if event.max_participants:
        remaining = event.max_participants - count
        spots = str(remaining) if remaining > 0 else "❌ Мест нет"

    price_text = f"{event.price} ₽" if event.price > 0 else "Бесплатно"
    text = (
        f"📌 <b>{event.title}</b>\n\n"
        f"📝 {event.description or 'Описание отсутствует'}\n\n"
        f"📅 Даты: {event.date_range}\n"
        f"👧 Возраст: {event.age_range}\n"
        f"💰 Стоимость: {price_text}\n"
        f"👥 Записалось: {count} чел. / Мест: {spots}"
    )
    await call.message.edit_text(text, reply_markup=event_detail_kb(event_id))


# ─────────────────────────────────────────────────────────────────────────────
# Начало записи — выбор участника
# ─────────────────────────────────────────────────────────────────────────────
@catalog_router.callback_query(F.data.startswith("register_event_"))
async def page_register_who(call: CallbackQuery, session_without_commit: AsyncSession):
    event_id = int(call.data.split("_")[-1])
    parent = await ParentDAO.get_with_children(
        session=session_without_commit,
        telegram_id=call.from_user.id
    )
    if not parent:
        await call.answer("Сначала введите /start", show_alert=True)
        return

    event = await EventDAO.find_one_or_none_by_id(data_id=event_id, session=session_without_commit)
    # Проверка заполнености
    if event and event.max_participants:
        count = await EventDAO.get_participants_count(session=session_without_commit, event_id=event_id)
        if count >= event.max_participants:
            await call.answer("К сожалению, все места заняты!", show_alert=True)
            return

    text = (
        f"✍️ <b>Запись на событие</b>\n\n"
        f"Кого хотите записать?\n"
        f"Выберите ребёнка из профиля или запишите другого участника:"
    )
    await call.message.edit_text(
        text,
        reply_markup=register_who_kb(event_id, parent.children)
    )


# ─────────────────────────────────────────────────────────────────────────────
# Регистрация ребёнка из профиля
# ─────────────────────────────────────────────────────────────────────────────
@catalog_router.callback_query(F.data.startswith("reg_child_"))
async def register_child(call: CallbackQuery, session_with_commit: AsyncSession):
    # reg_child_{event_id}_{child_id}
    parts = call.data.split("_")
    event_id = int(parts[2])
    child_id = int(parts[3])

    parent = await ParentDAO.find_one_or_none(
        session=session_with_commit,
        filters=TelegramIDFilter(telegram_id=call.from_user.id)
    )

    already = await RegistrationDAO.is_already_registered(
        session=session_with_commit,
        event_id=event_id,
        parent_id=parent.id,
        child_id=child_id
    )
    if already:
        await call.answer("⚠️ Этот ребёнок уже записан на событие!", show_alert=True)
        return

    reg = await RegistrationDAO.add(
        session=session_with_commit,
        values=RegistrationCreate(
            event_id=event_id,
            parent_id=parent.id,
            child_id=child_id,
            status='pending'
        )
    )

    event = await EventDAO.find_one_or_none_by_id(data_id=event_id, session=session_with_commit)

    # Уведомление администраторам
    for admin_id in settings.ADMIN_IDS:
        try:
            from bot.dao.dao import ChildDAO
            child = await ChildDAO.find_one_or_none_by_id(data_id=child_id, session=session_with_commit)
            uname = call.from_user.username
            user_info = f"@{uname} ({call.from_user.id})" if uname else f"ID {call.from_user.id}"
            await bot.send_message(
                admin_id,
                f"📝 Новая запись!\n\n"
                f"Событие: {event.title if event else event_id}\n"
                f"Участник: {child.full_name if child else child_id}\n"
                f"Родитель: {user_info}\n"
                f"Статус: ⏳ Ожидает подтверждения"
            )
        except Exception as e:
            logger.error(f"Не удалось уведомить администратора: {e}")

    await call.message.edit_text(
        f"✅ <b>Запись оформлена!</b>\n\n"
        f"Ваш ребёнок записан на событие.\n"
        f"Статус: ⏳ Ожидает подтверждения\n\n"
        f"Администратор свяжется с вами для подтверждения.",
        reply_markup=back_kb("home")
    )


# ─────────────────────────────────────────────────────────────────────────────
# Регистрация «другого» участника (FSM)
# ─────────────────────────────────────────────────────────────────────────────
@catalog_router.callback_query(F.data.startswith("reg_other_"))
async def start_reg_other(call: CallbackQuery, state: FSMContext):
    event_id = int(call.data.split("_")[-1])
    await state.set_state(RegisterOther.participant_name)
    await state.update_data(event_id=event_id)
    await call.message.edit_text(
        "✍️ Введите <b>имя и фамилию участника</b>, которого хотите записать:",
        reply_markup=cancel_kb()
    )


@catalog_router.message(RegisterOther.participant_name)
async def reg_other_name(message: Message, state: FSMContext):
    name = message.text.strip()
    await message.delete()
    await state.update_data(participant_name=name)
    await state.set_state(RegisterOther.confirm)

    data = await state.get_data()
    event_id = data['event_id']
    await message.answer(
        f"Подтвердите запись:\n\n"
        f"👤 Участник: <b>{name}</b>\n"
        f"📅 Событие ID: {event_id}\n\n"
        f"Всё верно?",
        reply_markup=confirm_kb(f"confirm_reg_other", "cancel_fsm")
    )


@catalog_router.callback_query(F.data == "confirm_reg_other", RegisterOther.confirm)
async def confirm_reg_other(call: CallbackQuery, state: FSMContext, session_with_commit: AsyncSession):
    data = await state.get_data()
    await state.clear()

    event_id = data['event_id']
    participant_name = data['participant_name']

    parent = await ParentDAO.find_one_or_none(
        session=session_with_commit,
        filters=TelegramIDFilter(telegram_id=call.from_user.id)
    )

    already = await RegistrationDAO.is_already_registered(
        session=session_with_commit,
        event_id=event_id,
        parent_id=parent.id,
        child_id=None
    )
    if already:
        await call.answer("⚠️ Вы уже записаны на это событие!", show_alert=True)
        await state.clear()
        return

    await RegistrationDAO.add(
        session=session_with_commit,
        values=RegistrationCreate(
            event_id=event_id,
            parent_id=parent.id,
            child_id=None,
            participant_name=participant_name,
            status='pending'
        )
    )

    event = await EventDAO.find_one_or_none_by_id(data_id=event_id, session=session_with_commit)
    for admin_id in settings.ADMIN_IDS:
        try:
            uname = call.from_user.username
            user_info = f"@{uname} ({call.from_user.id})" if uname else f"ID {call.from_user.id}"
            await bot.send_message(
                admin_id,
                f"📝 Новая запись!\n\n"
                f"Событие: {event.title if event else event_id}\n"
                f"Участник: {participant_name}\n"
                f"Записал: {user_info}\n"
                f"Статус: ⏳ Ожидает подтверждения"
            )
        except Exception as e:
            logger.error(f"Не удалось уведомить администратора: {e}")

    await call.message.edit_text(
        f"✅ <b>Запись оформлена!</b>\n\n"
        f"Участник <b>{participant_name}</b> записан на событие.\n"
        f"Статус: ⏳ Ожидает подтверждения.",
        reply_markup=back_kb("home")
    )
