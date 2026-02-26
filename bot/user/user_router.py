from aiogram import Router, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import Message, CallbackQuery
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import bot, settings
from bot.dao.dao import ParentDAO, ChildDAO, RegistrationDAO
from bot.user.kbs import (
    main_user_kb, children_kb, child_detail_kb, registrations_kb,
    reg_detail_kb, cancel_kb, confirm_kb, back_kb
)

def _main_kb(user_id: int):
    """Хелпер — передаёт webapp_url если задан."""
    return main_user_kb(user_id, webapp_url=settings.WEBAPP_URL)
from bot.user.schemas import TelegramIDFilter, ParentCreate, ChildCreate, ChildIDFilter, RegistrationIDFilter, \
    RegistrationStatusUpdate

user_router = Router()

CAMP_INFO = """
🏕️ <b>Лагерь «Родник»</b>

Добро пожаловать в наш уютный детский лагерь!

🌿 Мы предлагаем незабываемый отдых для детей в окружении природы.

📌 <b>Что нас выделяет:</b>
• Профессиональные вожатые
• Разнообразная программа смен
• Безопасное и уютное место
• Питание 4 раза в день

📞 Для вопросов: @rodnik_support
"""


# ─────────────────────────────────────────────────────────────────────────────
# FSM для добавления ребёнка
# ─────────────────────────────────────────────────────────────────────────────
class AddChild(StatesGroup):
    first_name = State()
    last_name = State()
    birth_date = State()
    notes = State()


# ─────────────────────────────────────────────────────────────────────────────
# /start и главное меню
# ─────────────────────────────────────────────────────────────────────────────
@user_router.message(CommandStart())
async def cmd_start(message: Message, session_with_commit: AsyncSession):
    user_id = message.from_user.id
    parent = await ParentDAO.find_one_or_none(
        session=session_with_commit,
        filters=TelegramIDFilter(telegram_id=user_id)
    )
    if not parent:
        values = ParentCreate(
            telegram_id=user_id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
            last_name=message.from_user.last_name,
        )
        await ParentDAO.add(session=session_with_commit, values=values)
        text = (
            f"🎉 <b>Добро пожаловать в лагерь «Родник»!</b>\n\n"
            f"Привет, {message.from_user.full_name}! Вы успешно зарегистрированы.\n"
            f"Выберите действие ниже 👇"
        )
    else:
        text = (
            f"👋 <b>С возвращением, {message.from_user.full_name}!</b>\n\n"
            f"Выберите действие 👇"
        )
    await message.answer(text, reply_markup=_main_kb(user_id))


@user_router.callback_query(F.data == "home")
async def page_home(call: CallbackQuery):
    await call.answer("Главная")
    await call.message.answer(
        f"👋 <b>{call.from_user.full_name}</b>, выберите действие:",
        reply_markup=_main_kb(call.from_user.id)
    )


@user_router.callback_query(F.data == "about")
async def page_about(call: CallbackQuery):
    await call.answer("О лагере")
    await call.message.edit_text(
        text=CAMP_INFO,
        reply_markup=back_kb("home")
    )


# ─────────────────────────────────────────────────────────────────────────────
# Профиль
# ─────────────────────────────────────────────────────────────────────────────
@user_router.callback_query(F.data == "my_profile")
async def page_profile(call: CallbackQuery, session_without_commit: AsyncSession):
    await call.answer("Профиль")
    parent = await ParentDAO.get_with_children(
        session=session_without_commit,
        telegram_id=call.from_user.id
    )
    if not parent:
        await call.message.edit_text("❌ Профиль не найден. Введите /start", reply_markup=back_kb("home"))
        return

    reg_stats = await RegistrationDAO.count(session=session_without_commit)
    children_count = len(parent.children)

    text = (
        f"👤 <b>Ваш профиль</b>\n\n"
        f"Имя: {parent.full_name}\n"
        f"Username: @{parent.username or '—'}\n"
        f"Телефон: {parent.phone or 'не указан'}\n\n"
        f"👶 Детей добавлено: {children_count}\n"
    )
    await call.message.edit_text(text, reply_markup=back_kb("home"))


# ─────────────────────────────────────────────────────────────────────────────
# Дети
# ─────────────────────────────────────────────────────────────────────────────
@user_router.callback_query(F.data == "my_children")
async def page_my_children(call: CallbackQuery, session_without_commit: AsyncSession):
    await call.answer("Мои дети")
    parent = await ParentDAO.get_with_children(
        session=session_without_commit,
        telegram_id=call.from_user.id
    )
    if not parent:
        await call.message.edit_text("❌ Сначала запустите бот командой /start")
        return

    if not parent.children:
        text = "👶 <b>У вас пока нет добавленных детей.</b>\n\nДобавьте ребёнка, чтобы записать его на смену."
    else:
        names = "\n".join(f"• {c.full_name}" for c in parent.children)
        text = f"👶 <b>Ваши дети ({len(parent.children)}):</b>\n\n{names}"

    await call.message.edit_text(text, reply_markup=children_kb(parent.children))


@user_router.callback_query(F.data.startswith("child_detail_"))
async def page_child_detail(call: CallbackQuery, session_without_commit: AsyncSession):
    child_id = int(call.data.split("_")[-1])
    child = await ChildDAO.find_one_or_none_by_id(data_id=child_id, session=session_without_commit)
    if not child:
        await call.answer("Ребёнок не найден", show_alert=True)
        return
    birth = child.birth_date.strftime("%d.%m.%Y") if child.birth_date else "не указана"
    text = (
        f"👶 <b>{child.full_name}</b>\n\n"
        f"Дата рождения: {birth}\n"
        f"Особые пометки: {child.notes or '—'}"
    )
    await call.message.edit_text(text, reply_markup=child_detail_kb(child_id))


@user_router.callback_query(F.data.startswith("delete_child_"))
async def page_delete_child_confirm(call: CallbackQuery):
    child_id = int(call.data.split("_")[-1])
    await call.message.edit_text(
        "❗ Вы уверены, что хотите удалить ребёнка?\n"
        "Все записи на события для этого ребёнка тоже будут удалены.",
        reply_markup=confirm_kb(f"confirm_delete_child_{child_id}", "my_children")
    )


@user_router.callback_query(F.data.startswith("confirm_delete_child_"))
async def do_delete_child(call: CallbackQuery, session_with_commit: AsyncSession):
    child_id = int(call.data.split("_")[-1])
    await ChildDAO.delete(session=session_with_commit, filters=ChildIDFilter(id=child_id))
    await call.answer("✅ Ребёнок удалён", show_alert=True)
    await call.message.edit_text(
        "Ребёнок удалён из списка.",
        reply_markup=back_kb("my_children")
    )


# ─────────────────────────────────────────────────────────────────────────────
# FSM добавления ребёнка
# ─────────────────────────────────────────────────────────────────────────────
@user_router.callback_query(F.data == "add_child")
async def start_add_child(call: CallbackQuery, state: FSMContext):
    await state.set_state(AddChild.first_name)
    await call.message.edit_text(
        "👶 <b>Добавление ребёнка</b>\n\nВведите <b>имя</b> ребёнка:",
        reply_markup=cancel_kb()
    )


@user_router.message(AddChild.first_name)
async def add_child_first_name(message: Message, state: FSMContext):
    await state.update_data(first_name=message.text.strip())
    await message.delete()
    await message.answer(
        "Введите <b>фамилию</b> ребёнка:",
        reply_markup=cancel_kb()
    )
    await state.set_state(AddChild.last_name)


@user_router.message(AddChild.last_name)
async def add_child_last_name(message: Message, state: FSMContext):
    await state.update_data(last_name=message.text.strip())
    await message.delete()
    await message.answer(
        "Введите <b>дату рождения</b> в формате ДД.ММ.ГГГГ (или напишите «—» чтобы пропустить):",
        reply_markup=cancel_kb()
    )
    await state.set_state(AddChild.birth_date)


@user_router.message(AddChild.birth_date)
async def add_child_birth_date(message: Message, state: FSMContext):
    from datetime import date
    text = message.text.strip()
    await message.delete()
    birth_date = None
    if text != "—":
        try:
            from datetime import datetime
            birth_date = datetime.strptime(text, "%d.%m.%Y").date()
        except ValueError:
            await message.answer("❌ Неверный формат даты. Попробуйте ещё раз (ДД.ММ.ГГГГ):", reply_markup=cancel_kb())
            return
    await state.update_data(birth_date=birth_date)
    await message.answer(
        "Добавьте <b>особые пометки</b> (аллергии, особенности здоровья и т.д.) или напишите «—»:",
        reply_markup=cancel_kb()
    )
    await state.set_state(AddChild.notes)


@user_router.message(AddChild.notes)
async def add_child_notes(message: Message, state: FSMContext, session_with_commit: AsyncSession):
    notes_text = message.text.strip()
    await message.delete()
    data = await state.get_data()
    await state.clear()

    parent = await ParentDAO.find_one_or_none(
        session=session_with_commit,
        filters=TelegramIDFilter(telegram_id=message.from_user.id)
    )
    if not parent:
        await message.answer("❌ Ошибка: профиль не найден. Введите /start")
        return

    child_data = ChildCreate(
        parent_id=parent.id,
        first_name=data['first_name'],
        last_name=data['last_name'],
        birth_date=data.get('birth_date'),
        notes=notes_text if notes_text != "—" else None,
    )
    child = await ChildDAO.add(session=session_with_commit, values=child_data)
    await message.answer(
        f"✅ <b>{child.full_name}</b> добавлен(а) в ваш список детей!",
        reply_markup=back_kb("my_children")
    )


@user_router.callback_query(F.data == "cancel_fsm")
async def cancel_fsm(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.answer("Отменено")
    await call.message.edit_text(
        "Действие отменено. Выберите раздел:",
        reply_markup=_main_kb(call.from_user.id)
    )


# ─────────────────────────────────────────────────────────────────────────────
# Мои записи
# ─────────────────────────────────────────────────────────────────────────────
@user_router.callback_query(F.data == "my_registrations")
async def page_my_registrations(call: CallbackQuery, session_without_commit: AsyncSession):
    await call.answer("Мои записи")
    regs = await ParentDAO.get_registrations_with_details(
        session=session_without_commit,
        telegram_id=call.from_user.id
    )
    active_regs = [r for r in regs if r.status != 'cancelled']
    if not active_regs:
        await call.message.edit_text(
            "📋 <b>У вас нет активных записей.</b>\n\nПерейдите в «Ближайшие события», чтобы записаться!",
            reply_markup=back_kb("home")
        )
        return
    await call.message.edit_text(
        f"📋 <b>Ваши записи ({len(active_regs)}):</b>",
        reply_markup=registrations_kb(active_regs)
    )


@user_router.callback_query(F.data.startswith("reg_detail_"))
async def page_reg_detail(call: CallbackQuery, session_without_commit: AsyncSession):
    reg_id = int(call.data.split("_")[-1])
    regs = await ParentDAO.get_registrations_with_details(
        session=session_without_commit,
        telegram_id=call.from_user.id
    )
    reg = next((r for r in regs if r.id == reg_id), None)
    if not reg:
        await call.answer("Запись не найдена", show_alert=True)
        return

    status_map = {
        'pending': '⏳ Ожидает подтверждения',
        'confirmed': '✅ Подтверждена',
        'cancelled': '❌ Отменена',
        'waitlist': '🕐 Лист ожидания',
    }
    text = (
        f"📝 <b>Запись #{reg.id}</b>\n\n"
        f"📅 Событие: {reg.event.title}\n"
        f"👤 Участник: {reg.display_name}\n"
        f"📍 Статус: {status_map.get(reg.status, reg.status)}\n"
        f"💬 Комментарий: {reg.comment or '—'}\n"
        f"🗓️ Дата записи: {reg.created_at.strftime('%d.%m.%Y %H:%M')}"
    )
    await call.message.edit_text(text, reply_markup=reg_detail_kb(reg_id))


@user_router.callback_query(F.data.startswith("cancel_reg_"))
async def cancel_registration(call: CallbackQuery, session_with_commit: AsyncSession):
    reg_id = int(call.data.split("_")[-1])
    await RegistrationDAO.update(
        session=session_with_commit,
        filters=RegistrationIDFilter(id=reg_id),
        values=RegistrationStatusUpdate(status='cancelled')
    )
    await call.answer("✅ Запись отменена", show_alert=True)
    await call.message.edit_text(
        "Запись успешно отменена.",
        reply_markup=back_kb("my_registrations")
    )
