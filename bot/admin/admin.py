from datetime import datetime
from typing import Optional

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import CallbackQuery, Message
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import settings, bot
from bot.dao.dao import ParentDAO, EventDAO, RegistrationDAO
from bot.admin.kbs import (
    admin_main_kb, admin_events_kb, admin_event_detail_kb,
    admin_registrations_kb, admin_reg_manage_kb,
    confirm_delete_kb, cancel_admin_kb
)
from bot.admin.schemas import (
    EventCreate, EventIDFilter, EventToggleActive,
    RegistrationIDFilter, RegistrationStatusUpdate
)

admin_router = Router()

# ─────────────────────────────────────────────────────────────────────────────
# FSM для создания события
# ─────────────────────────────────────────────────────────────────────────────
class CreateEvent(StatesGroup):
    title = State()
    description = State()
    start_date = State()
    end_date = State()
    price = State()
    max_participants = State()
    age_min = State()
    age_max = State()
    confirm = State()


# FSM для рассылки
class Broadcast(StatesGroup):
    message_text = State()
    confirm = State()


# ─────────────────────────────────────────────────────────────────────────────
# Главная страница админки
# ─────────────────────────────────────────────────────────────────────────────
@admin_router.callback_query(F.data == "admin_panel", F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_main(call: CallbackQuery):
    await call.answer("Панель управления")
    await call.message.edit_text(
        "⚙️ <b>Панель управления лагерем «Родник»</b>\n\nВыберите раздел:",
        reply_markup=admin_main_kb()
    )


# ─────────────────────────────────────────────────────────────────────────────
# Статистика
# ─────────────────────────────────────────────────────────────────────────────
@admin_router.callback_query(F.data == "admin_stats", F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_stats(call: CallbackQuery, session_without_commit: AsyncSession):
    await call.answer("Загрузка статистики...")
    parent_stats = await ParentDAO.get_statistics(session=session_without_commit)
    reg_stats = await RegistrationDAO.get_total_stats(session=session_without_commit)
    events_count = await EventDAO.count(session=session_without_commit)
    active_events_count = await EventDAO.count(
        session=session_without_commit,
        filters=type('F', (), {'model_dump': lambda s, **kw: {'is_active': True}})()
    )

    text = (
        "📊 <b>Статистика лагеря «Родник»</b>\n\n"
        "👨‍👩‍👧 <b>Родители:</b>\n"
        f"  Всего: {parent_stats['total']}\n"
        f"  Сегодня: +{parent_stats['today']}\n"
        f"  За неделю: +{parent_stats['week']}\n"
        f"  За месяц: +{parent_stats['month']}\n\n"
        "📅 <b>События:</b>\n"
        f"  Всего создано: {events_count}\n\n"
        "📋 <b>Записи:</b>\n"
        f"  Всего: {reg_stats['total']}\n"
        f"  Подтверждено: {reg_stats['confirmed']}\n"
        f"  Ожидают: {reg_stats['pending']}\n"
    )
    await call.message.edit_text(text, reply_markup=admin_main_kb())


# ─────────────────────────────────────────────────────────────────────────────
# Управление событиями
# ─────────────────────────────────────────────────────────────────────────────
@admin_router.callback_query(F.data == "admin_events", F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_events(call: CallbackQuery, session_without_commit: AsyncSession):
    await call.answer("События")
    events = await EventDAO.find_all(session=session_without_commit)
    await call.message.edit_text(
        f"📅 <b>Управление событиями</b>\n\nВсего событий: {len(events)}",
        reply_markup=admin_events_kb(events)
    )


@admin_router.callback_query(F.data.startswith("admin_event_"), F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_event_detail(call: CallbackQuery, session_without_commit: AsyncSession):
    if "_participants_" in call.data or "_toggle_" in call.data or "_delete_" in call.data or "_confirm_delete_" in call.data:
        return  # обработается ниже
    event_id = int(call.data.split("_")[-1])
    event = await EventDAO.find_one_or_none_by_id(data_id=event_id, session=session_without_commit)
    if not event:
        await call.answer("Событие не найдено", show_alert=True)
        return
    count = await EventDAO.get_participants_count(session=session_without_commit, event_id=event_id)
    price_text = f"{event.price} ₽" if event.price > 0 else "Бесплатно"
    max_text = str(event.max_participants) if event.max_participants else "∞"
    text = (
        f"📌 <b>{event.title}</b>\n\n"
        f"📝 {event.description or '—'}\n\n"
        f"📅 {event.date_range}\n"
        f"👧 Возраст: {event.age_range}\n"
        f"💰 Стоимость: {price_text}\n"
        f"👥 Записалось: {count} / {max_text}\n"
        f"Статус: {'✅ Активно' if event.is_active else '❌ Неактивно'}"
    )
    await call.message.edit_text(text, reply_markup=admin_event_detail_kb(event_id, event.is_active))


@admin_router.callback_query(F.data.startswith("admin_toggle_event_"), F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_toggle_event(call: CallbackQuery, session_with_commit: AsyncSession):
    event_id = int(call.data.split("_")[-1])
    event = await EventDAO.find_one_or_none_by_id(data_id=event_id, session=session_with_commit)
    if not event:
        await call.answer("Событие не найдено", show_alert=True)
        return
    new_status = not event.is_active
    await EventDAO.update(
        session=session_with_commit,
        filters=EventIDFilter(id=event_id),
        values=EventToggleActive(is_active=new_status)
    )
    status_text = "активировано ✅" if new_status else "деактивировано ❌"
    await call.answer(f"Событие {status_text}", show_alert=True)
    # Обновляем страницу
    event.is_active = new_status
    count = await EventDAO.get_participants_count(session=session_with_commit, event_id=event_id)
    price_text = f"{event.price} ₽" if event.price > 0 else "Бесплатно"
    max_text = str(event.max_participants) if event.max_participants else "∞"
    text = (
        f"📌 <b>{event.title}</b>\n\n"
        f"📝 {event.description or '—'}\n\n"
        f"📅 {event.date_range}\n"
        f"👧 Возраст: {event.age_range}\n"
        f"💰 Стоимость: {price_text}\n"
        f"👥 Записалось: {count} / {max_text}\n"
        f"Статус: {'✅ Активно' if new_status else '❌ Неактивно'}"
    )
    await call.message.edit_text(text, reply_markup=admin_event_detail_kb(event_id, new_status))


@admin_router.callback_query(F.data.startswith("admin_delete_event_"), F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_delete_event_confirm(call: CallbackQuery, session_without_commit: AsyncSession):
    event_id = int(call.data.split("_")[-1])
    event = await EventDAO.find_one_or_none_by_id(data_id=event_id, session=session_without_commit)
    await call.message.edit_text(
        f"❗ Удалить событие <b>{event.title if event else event_id}</b>?\n\n"
        "Все записи участников тоже будут удалены!",
        reply_markup=confirm_delete_kb(event_id)
    )


@admin_router.callback_query(F.data.startswith("admin_confirm_delete_"), F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_confirm_delete_event(call: CallbackQuery, session_with_commit: AsyncSession):
    event_id = int(call.data.split("_")[-1])
    await EventDAO.delete(session=session_with_commit, filters=EventIDFilter(id=event_id))
    await call.answer("✅ Событие удалено", show_alert=True)
    events = await EventDAO.find_all(session=session_with_commit)
    await call.message.edit_text(
        f"📅 <b>Управление событиями</b>\n\nВсего событий: {len(events)}",
        reply_markup=admin_events_kb(events)
    )


# ─────────────────────────────────────────────────────────────────────────────
# FSM создания события
# ─────────────────────────────────────────────────────────────────────────────
@admin_router.callback_query(F.data == "admin_create_event", F.from_user.id.in_(settings.ADMIN_IDS))
async def start_create_event(call: CallbackQuery, state: FSMContext):
    await state.set_state(CreateEvent.title)
    await call.message.edit_text(
        "➕ <b>Создание события</b>\n\nВведите <b>название</b> события:",
        reply_markup=cancel_admin_kb()
    )


@admin_router.message(CreateEvent.title, F.from_user.id.in_(settings.ADMIN_IDS))
async def create_event_title(message: Message, state: FSMContext):
    await state.update_data(title=message.html_text.strip())
    await message.delete()
    await message.answer(
        "Введите <b>описание</b> события (или «—» чтобы пропустить):",
        reply_markup=cancel_admin_kb()
    )
    await state.set_state(CreateEvent.description)


@admin_router.message(CreateEvent.description, F.from_user.id.in_(settings.ADMIN_IDS))
async def create_event_description(message: Message, state: FSMContext):
    text = message.html_text.strip()
    await state.update_data(description=None if text == "—" else text)
    await message.delete()
    await message.answer(
        "Введите <b>дату начала</b> в формате ДД.ММ.ГГГГ (или «—»):",
        reply_markup=cancel_admin_kb()
    )
    await state.set_state(CreateEvent.start_date)


@admin_router.message(CreateEvent.start_date, F.from_user.id.in_(settings.ADMIN_IDS))
async def create_event_start_date(message: Message, state: FSMContext):
    text = message.text.strip()
    await message.delete()
    start_date = None
    if text != "—":
        try:
            start_date = datetime.strptime(text, "%d.%m.%Y").date()
        except ValueError:
            await message.answer("❌ Неверный формат. Введите дату в формате ДД.ММ.ГГГГ:", reply_markup=cancel_admin_kb())
            return
    await state.update_data(start_date=start_date)
    await message.answer(
        "Введите <b>дату окончания</b> в формате ДД.ММ.ГГГГ (или «—»):",
        reply_markup=cancel_admin_kb()
    )
    await state.set_state(CreateEvent.end_date)


@admin_router.message(CreateEvent.end_date, F.from_user.id.in_(settings.ADMIN_IDS))
async def create_event_end_date(message: Message, state: FSMContext):
    text = message.text.strip()
    await message.delete()
    end_date = None
    if text != "—":
        try:
            end_date = datetime.strptime(text, "%d.%m.%Y").date()
        except ValueError:
            await message.answer("❌ Неверный формат. Введите дату ДД.ММ.ГГГГ:", reply_markup=cancel_admin_kb())
            return
    await state.update_data(end_date=end_date)
    await message.answer(
        "Введите <b>стоимость</b> участия в рублях (0 = бесплатно):",
        reply_markup=cancel_admin_kb()
    )
    await state.set_state(CreateEvent.price)


@admin_router.message(CreateEvent.price, F.from_user.id.in_(settings.ADMIN_IDS))
async def create_event_price(message: Message, state: FSMContext):
    await message.delete()
    try:
        price = int(message.text.strip())
        if price < 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Введите целое неотрицательное число:", reply_markup=cancel_admin_kb())
        return
    await state.update_data(price=price)
    await message.answer(
        "Максимальное количество участников (или «—» без ограничений):",
        reply_markup=cancel_admin_kb()
    )
    await state.set_state(CreateEvent.max_participants)


@admin_router.message(CreateEvent.max_participants, F.from_user.id.in_(settings.ADMIN_IDS))
async def create_event_max(message: Message, state: FSMContext):
    text = message.text.strip()
    await message.delete()
    max_p = None
    if text != "—":
        try:
            max_p = int(text)
            if max_p <= 0:
                raise ValueError
        except ValueError:
            await message.answer("❌ Введите целое положительное число:", reply_markup=cancel_admin_kb())
            return
    await state.update_data(max_participants=max_p)
    await message.answer(
        "Минимальный возраст участников (или «—»):",
        reply_markup=cancel_admin_kb()
    )
    await state.set_state(CreateEvent.age_min)


@admin_router.message(CreateEvent.age_min, F.from_user.id.in_(settings.ADMIN_IDS))
async def create_event_age_min(message: Message, state: FSMContext):
    text = message.text.strip()
    await message.delete()
    age_min = None
    if text != "—":
        try:
            age_min = int(text)
        except ValueError:
            await message.answer("❌ Введите целое число:", reply_markup=cancel_admin_kb())
            return
    await state.update_data(age_min=age_min)
    await message.answer(
        "Максимальный возраст участников (или «—»):",
        reply_markup=cancel_admin_kb()
    )
    await state.set_state(CreateEvent.age_max)


@admin_router.message(CreateEvent.age_max, F.from_user.id.in_(settings.ADMIN_IDS))
async def create_event_age_max(message: Message, state: FSMContext):
    text = message.text.strip()
    await message.delete()
    age_max = None
    if text != "—":
        try:
            age_max = int(text)
        except ValueError:
            await message.answer("❌ Введите целое число:", reply_markup=cancel_admin_kb())
            return
    await state.update_data(age_max=age_max)
    await state.set_state(CreateEvent.confirm)

    data = await state.get_data()
    start = data.get('start_date')
    end = data.get('end_date')
    price = data.get('price', 0)
    max_p = data.get('max_participants')
    age_min = data.get('age_min')
    age_max_val = age_max

    date_str = "Не указаны"
    if start and end:
        date_str = f"{start.strftime('%d.%m.%Y')} — {end.strftime('%d.%m.%Y')}"
    elif start:
        date_str = f"с {start.strftime('%d.%m.%Y')}"

    age_str = "Без ограничений"
    if age_min and age_max_val:
        age_str = f"{age_min}–{age_max_val} лет"
    elif age_min:
        age_str = f"от {age_min} лет"
    elif age_max_val:
        age_str = f"до {age_max_val} лет"

    summary = (
        f"📌 <b>Проверьте данные события:</b>\n\n"
        f"Название: {data['title']}\n"
        f"Описание: {data.get('description') or '—'}\n"
        f"Даты: {date_str}\n"
        f"Стоимость: {price} ₽\n"
        f"Мест: {max_p or '∞'}\n"
        f"Возраст: {age_str}"
    )
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Создать", callback_data="confirm_create_event")
    kb.button(text="❌ Отмена", callback_data="admin_panel")
    kb.adjust(2)
    await message.answer(summary, reply_markup=kb.as_markup())


@admin_router.callback_query(
    F.data == "confirm_create_event",
    F.from_user.id.in_(settings.ADMIN_IDS),
    CreateEvent.confirm
)
async def confirm_create_event(call: CallbackQuery, state: FSMContext, session_with_commit: AsyncSession):
    data = await state.get_data()
    await state.clear()
    event_data = EventCreate(
        title=data['title'],
        description=data.get('description'),
        start_date=data.get('start_date'),
        end_date=data.get('end_date'),
        price=data.get('price', 0),
        max_participants=data.get('max_participants'),
        age_min=data.get('age_min'),
        age_max=data.get('age_max'),
        is_active=True,
    )
    event = await EventDAO.add(session=session_with_commit, values=event_data)
    await call.answer(f"✅ Событие создано!", show_alert=True)
    events = await EventDAO.find_all(session=session_with_commit)
    await call.message.edit_text(
        f"✅ Событие «{event.title}» создано!\n\nВсего событий: {len(events)}",
        reply_markup=admin_events_kb(events)
    )


# ─────────────────────────────────────────────────────────────────────────────
# Записи участников
# ─────────────────────────────────────────────────────────────────────────────
@admin_router.callback_query(F.data == "admin_registrations", F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_registrations(call: CallbackQuery, session_without_commit: AsyncSession):
    await call.answer("Записи")
    events = await EventDAO.find_all(session=session_without_commit)
    await call.message.edit_text(
        "📋 <b>Записи на события</b>\n\nВыберите событие для просмотра записей:",
        reply_markup=admin_registrations_kb(events)
    )


@admin_router.callback_query(F.data.startswith("admin_regs_event_"), F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_show_event_regs(call: CallbackQuery, session_without_commit: AsyncSession):
    event_id = int(call.data.split("_")[-1])
    event = await EventDAO.find_one_or_none_by_id(data_id=event_id, session=session_without_commit)
    regs = await RegistrationDAO.get_event_registrations_full(session=session_without_commit, event_id=event_id)

    if not regs:
        await call.answer("Нет записей на это событие", show_alert=True)
        return

    status_map = {
        'pending': '⏳',
        'confirmed': '✅',
        'cancelled': '❌',
        'waitlist': '🕐',
    }

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    kb = InlineKeyboardBuilder()
    for reg in regs:
        icon = status_map.get(reg.status, '❓')
        name = reg.display_name
        parent_info = f"@{reg.parent.username}" if reg.parent and reg.parent.username else f"ID{reg.parent.telegram_id if reg.parent else '?'}"
        kb.button(
            text=f"{icon} {name} ({parent_info})",
            callback_data=f"admin_reg_detail_{reg.id}"
        )
    kb.button(text="◀️ Назад", callback_data="admin_registrations")
    kb.adjust(1)

    await call.message.edit_text(
        f"📋 <b>Записи на «{event.title if event else event_id}»</b>\n"
        f"Всего: {len(regs)} чел.",
        reply_markup=kb.as_markup()
    )


@admin_router.callback_query(F.data.startswith("admin_reg_detail_"), F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_reg_detail(call: CallbackQuery, session_without_commit: AsyncSession):
    reg_id = int(call.data.split("_")[-1])
    regs = await RegistrationDAO.find_all(session=session_without_commit)
    # Грузим конкретную запись с деталями
    from sqlalchemy.future import select
    from bot.dao.models import Registration
    from sqlalchemy.orm import selectinload
    result = await session_without_commit.execute(
        select(Registration)
        .options(
            selectinload(Registration.parent),
            selectinload(Registration.child),
            selectinload(Registration.event),
        )
        .filter(Registration.id == reg_id)
    )
    reg = result.scalar_one_or_none()
    if not reg:
        await call.answer("Запись не найдена", show_alert=True)
        return

    status_map = {
        'pending': '⏳ Ожидает',
        'confirmed': '✅ Подтверждена',
        'cancelled': '❌ Отменена',
        'waitlist': '🕐 Лист ожидания',
    }
    parent = reg.parent
    parent_info = f"@{parent.username} (ID: {parent.telegram_id})" if parent and parent.username else f"ID: {parent.telegram_id if parent else '?'}"

    text = (
        f"📝 <b>Запись #{reg.id}</b>\n\n"
        f"Событие: {reg.event.title if reg.event else '?'}\n"
        f"Участник: {reg.display_name}\n"
        f"Родитель: {parent_info}\n"
        f"Статус: {status_map.get(reg.status, reg.status)}\n"
        f"Дата записи: {reg.created_at.strftime('%d.%m.%Y %H:%M')}"
    )
    await call.message.edit_text(text, reply_markup=admin_reg_manage_kb(reg_id, reg.status))


@admin_router.callback_query(F.data.startswith("admin_reg_confirm_"), F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_confirm_reg(call: CallbackQuery, session_with_commit: AsyncSession):
    reg_id = int(call.data.split("_")[-1])
    await _change_reg_status(call, session_with_commit, reg_id, 'confirmed', '✅ Запись подтверждена!')


@admin_router.callback_query(F.data.startswith("admin_reg_waitlist_"), F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_waitlist_reg(call: CallbackQuery, session_with_commit: AsyncSession):
    reg_id = int(call.data.split("_")[-1])
    await _change_reg_status(call, session_with_commit, reg_id, 'waitlist', '🕐 Перемещено в лист ожидания')


@admin_router.callback_query(F.data.startswith("admin_reg_cancel_"), F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_cancel_reg(call: CallbackQuery, session_with_commit: AsyncSession):
    reg_id = int(call.data.split("_")[-1])
    await _change_reg_status(call, session_with_commit, reg_id, 'cancelled', '❌ Запись отменена')


async def _change_reg_status(call: CallbackQuery, session: AsyncSession, reg_id: int, new_status: str, msg: str):
    from sqlalchemy.future import select
    from bot.dao.models import Registration
    from sqlalchemy.orm import selectinload

    await RegistrationDAO.update(
        session=session,
        filters=RegistrationIDFilter(id=reg_id),
        values=RegistrationStatusUpdate(status=new_status)
    )

    # Уведомить родителя
    result = await session.execute(
        select(Registration)
        .options(selectinload(Registration.parent), selectinload(Registration.event))
        .filter(Registration.id == reg_id)
    )
    reg = result.scalar_one_or_none()
    if reg and reg.parent:
        status_text = {
            'confirmed': '✅ Ваша запись подтверждена!',
            'cancelled': '❌ Ваша запись отменена.',
            'waitlist': '🕐 Вы переведены в лист ожидания.',
        }.get(new_status, 'Статус записи изменён.')
        try:
            await bot.send_message(
                reg.parent.telegram_id,
                f"{status_text}\n\n"
                f"Событие: {reg.event.title if reg.event else '?'}\n"
                f"Участник: {reg.display_name}"
            )
        except Exception as e:
            logger.error(f"Не удалось уведомить родителя: {e}")

    await call.answer(msg, show_alert=True)
    await call.message.edit_text(
        f"{msg}\n\nЗапись #{reg_id} обновлена.",
        reply_markup=admin_reg_manage_kb(reg_id, new_status)
    )


# ─────────────────────────────────────────────────────────────────────────────
# Список участников события
# ─────────────────────────────────────────────────────────────────────────────
@admin_router.callback_query(F.data.startswith("admin_event_participants_"), F.from_user.id.in_(settings.ADMIN_IDS))
async def admin_event_participants(call: CallbackQuery, session_without_commit: AsyncSession):
    event_id = int(call.data.split("_")[-1])
    event = await EventDAO.find_one_or_none_by_id(data_id=event_id, session=session_without_commit)
    regs = await RegistrationDAO.get_event_registrations_full(session=session_without_commit, event_id=event_id)

    if not regs:
        await call.answer("Нет участников", show_alert=True)
        return

    lines = [f"👥 <b>Участники: {event.title if event else event_id}</b>\n"]
    for i, reg in enumerate(regs, 1):
        status_icon = {"pending": "⏳", "confirmed": "✅", "cancelled": "❌", "waitlist": "🕐"}.get(reg.status, "❓")
        parent_info = f"@{reg.parent.username}" if reg.parent and reg.parent.username else f"ID{reg.parent.telegram_id if reg.parent else '?'}"
        lines.append(f"{i}. {status_icon} {reg.display_name} — {parent_info}")

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    kb = InlineKeyboardBuilder()
    kb.button(text="◀️ Назад", callback_data=f"admin_event_{event_id}")
    await call.message.edit_text("\n".join(lines), reply_markup=kb.as_markup())


# ─────────────────────────────────────────────────────────────────────────────
# Рассылка
# ─────────────────────────────────────────────────────────────────────────────
@admin_router.callback_query(F.data == "admin_broadcast", F.from_user.id.in_(settings.ADMIN_IDS))
async def start_broadcast(call: CallbackQuery, state: FSMContext):
    await state.set_state(Broadcast.message_text)
    await call.message.edit_text(
        "📣 <b>Рассылка всем пользователям</b>\n\nВведите текст сообщения:",
        reply_markup=cancel_admin_kb()
    )


@admin_router.message(Broadcast.message_text, F.from_user.id.in_(settings.ADMIN_IDS))
async def broadcast_text(message: Message, state: FSMContext):
    await state.update_data(broadcast_text=message.html_text)
    await message.delete()
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Отправить", callback_data="confirm_broadcast")
    kb.button(text="❌ Отмена", callback_data="admin_panel")
    kb.adjust(2)
    await state.set_state(Broadcast.confirm)
    await message.answer(
        f"Предпросмотр сообщения:\n\n{message.html_text}\n\n<b>Отправить всем?</b>",
        reply_markup=kb.as_markup()
    )


@admin_router.callback_query(F.data == "confirm_broadcast", F.from_user.id.in_(settings.ADMIN_IDS), Broadcast.confirm)
async def confirm_broadcast(call: CallbackQuery, state: FSMContext, session_without_commit: AsyncSession):
    data = await state.get_data()
    text = data.get('broadcast_text', '')
    await state.clear()

    parents = await ParentDAO.find_all(session=session_without_commit)
    success = 0
    failed = 0
    for parent in parents:
        try:
            await bot.send_message(parent.telegram_id, text)
            success += 1
        except Exception:
            failed += 1

    await call.message.edit_text(
        f"📣 <b>Рассылка завершена!</b>\n\n"
        f"✅ Отправлено: {success}\n"
        f"❌ Ошибок: {failed}",
        reply_markup=admin_main_kb()
    )
