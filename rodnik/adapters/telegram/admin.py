"""Админ в боте: статистика, события, записи, рассылка (сценарии 8-11)."""

from datetime import datetime
from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.adapters.telegram import admin_kbs as akbs
from rodnik.adapters.telegram.filters import IsAdmin
from rodnik.adapters.telegram.screens import price_text
from rodnik.config import Settings
from rodnik.core import texts
from rodnik.core.models import Event, RegistrationStatus
from rodnik.core.services import accounts, events, notifications, registrations

router = Router(name="admin")
router.callback_query.filter(IsAdmin())
router.message.filter(IsAdmin())

SKIP = {"—", "-", "–"}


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


class Broadcast(StatesGroup):
    text = State()
    confirm = State()


def panel_text(settings: Settings) -> str:
    web = (
        f'<a href="{escape(settings.admin_url)}">веб-админке</a>'
        if settings.admin_url
        else "веб-админке"
    )
    return (
        "⚙️ <b>Панель управления лагерем «Родник»</b>\n\n"
        f"Подробное управление участниками в {web}.\nВыберите раздел:"
    )


@router.callback_query(F.data == "admin_panel")
async def admin_main(call: CallbackQuery, state: FSMContext, settings: Settings):
    await state.clear()
    await call.answer()
    await call.message.edit_text(panel_text(settings), reply_markup=akbs.admin_main_kb())


@router.message(Command("admin"))
async def admin_command(message: Message, state: FSMContext, settings: Settings):
    await state.clear()
    await message.answer(panel_text(settings), reply_markup=akbs.admin_main_kb())


@router.callback_query(F.data == "admin_stats")
async def admin_stats(call: CallbackQuery, session: AsyncSession):
    await call.answer()
    acc = await accounts.stats(session)
    regs = await registrations.stats(session)
    all_events = await events.list_all(session)
    text = (
        "📊 <b>Статистика лагеря «Родник»</b>\n\n"
        "👨‍👩‍👧 <b>Заявители:</b>\n"
        f"  Всего: {acc['total']}\n"
        f"  Сегодня: +{acc['today']}\n"
        f"  За неделю: +{acc['week']}\n"
        f"  За месяц: +{acc['month']}\n\n"
        f"📅 <b>События:</b> {len(all_events)}, "
        f"активных {sum(e.is_active for e in all_events)}\n\n"
        "📋 <b>Записи:</b>\n"
        f"  Всего: {regs['total']}\n"
        f"  Подтверждено: {regs['confirmed']}\n"
        f"  Ожидают: {regs['pending']}"
    )
    await call.message.edit_text(text, reply_markup=akbs.admin_main_kb())


# События


async def _events_screen(call: CallbackQuery, session: AsyncSession, head: str = "") -> None:
    all_events = await events.list_all(session)
    await call.message.edit_text(
        f"{head}📅 <b>Управление событиями</b>\n\nВсего событий: {len(all_events)}",
        reply_markup=akbs.admin_events_kb(all_events),
    )


async def _event_screen(call: CallbackQuery, session: AsyncSession, event: Event) -> None:
    count = await events.participants_count(session, event.id)
    text = (
        f"📌 <b>{escape(event.title)}</b>\n\n"
        f"📝 {escape(event.description or '—')}\n\n"
        f"📅 {event.date_range}\n"
        f"👧 Возраст: {event.age_range}\n"
        f"💰 Стоимость: {price_text(event)}\n"
        f"👥 Записалось: {count} / {event.max_participants or '∞'}\n"
        f"Статус: {'✅ Активно' if event.is_active else '❌ Неактивно'}"
    )
    await call.message.edit_text(
        text, reply_markup=akbs.admin_event_detail_kb(event.id, event.is_active)
    )


@router.callback_query(F.data == "admin_events")
async def admin_events(call: CallbackQuery, state: FSMContext, session: AsyncSession):
    await state.clear()
    await call.answer()
    await _events_screen(call, session)


@router.callback_query(F.data.regexp(r"^admin_event_(\d+)$").as_("m"))
async def admin_event_detail(call: CallbackQuery, m, session: AsyncSession):
    event = await events.get(session, int(m[1]))
    if event is None:
        await call.answer("Событие не найдено", show_alert=True)
        return
    await call.answer()
    await _event_screen(call, session, event)


@router.callback_query(F.data.regexp(r"^admin_toggle_event_(\d+)$").as_("m"))
async def admin_toggle_event(call: CallbackQuery, m, session: AsyncSession):
    event = await events.get(session, int(m[1]))
    if event is None:
        await call.answer("Событие не найдено", show_alert=True)
        return
    await events.set_active(session, event.id, not event.is_active)
    await call.answer("Событие включено ✅" if event.is_active else "Событие выключено ❌")
    await _event_screen(call, session, event)


@router.callback_query(F.data.regexp(r"^admin_delete_event_(\d+)$").as_("m"))
async def admin_delete_event(call: CallbackQuery, m, session: AsyncSession):
    event = await events.get(session, int(m[1]))
    if event is None:
        await call.answer("Событие не найдено", show_alert=True)
        return
    await call.answer()
    await call.message.edit_text(
        f"❗ Удалить событие <b>{escape(event.title)}</b>?\n\n"
        "Все записи участников тоже будут удалены!",
        reply_markup=akbs.confirm_delete_kb(event.id),
    )


@router.callback_query(F.data.regexp(r"^admin_confirm_delete_(\d+)$").as_("m"))
async def admin_confirm_delete(call: CallbackQuery, m, session: AsyncSession):
    deleted = await events.delete(session, int(m[1]))
    await call.answer("✅ Событие удалено" if deleted else "Событие не найдено")
    await _events_screen(call, session)


@router.callback_query(F.data.regexp(r"^admin_event_participants_(\d+)$").as_("m"))
async def admin_event_participants(call: CallbackQuery, m, session: AsyncSession):
    event = await events.get(session, int(m[1]))
    regs = await registrations.list_for_event(session, int(m[1]))
    if event is None or not regs:
        await call.answer("Нет участников", show_alert=True)
        return
    await call.answer()
    lines = [f"👥 <b>Участники: {escape(event.title)}</b>\n"]
    for i, reg in enumerate(regs, 1):
        icon = texts.STATUS_ICONS.get(reg.status, "❓")
        lines.append(
            f"{i}. {icon} {escape(reg.display_name)} — "
            f"{escape(reg.guardian_name)}, {reg.guardian_phone}"
        )
    await call.message.edit_text(
        "\n".join(lines), reply_markup=akbs.back_kb(f"admin_event_{event.id}")
    )


# Создание события


def _parse_date(text: str):
    return None if text in SKIP else datetime.strptime(text, "%d.%m.%Y").date()


def _parse_int(text: str, minimum: int):
    if text in SKIP:
        return None
    value = int(text)
    if value < minimum:
        raise ValueError
    return value


# шаг: (поле, разбор, текст ошибки, следующий шаг, вопрос следующего шага)
_STEPS = {
    CreateEvent.title: ("title", str, "", CreateEvent.description,
                        "Введите <b>описание</b> события (или «—»):"),
    CreateEvent.description: ("description", lambda t: None if t in SKIP else t, "",
                              CreateEvent.start_date,
                              "Введите <b>дату начала</b> ДД.ММ.ГГГГ (или «—»):"),
    CreateEvent.start_date: ("start_date", _parse_date, "❌ Введите дату ДД.ММ.ГГГГ:",
                             CreateEvent.end_date,
                             "Введите <b>дату окончания</b> ДД.ММ.ГГГГ (или «—»):"),
    CreateEvent.end_date: ("end_date", _parse_date, "❌ Введите дату ДД.ММ.ГГГГ:",
                           CreateEvent.price,
                           "Введите <b>стоимость</b> в рублях (0 = бесплатно):"),
    CreateEvent.price: ("price", lambda t: _parse_int(t, 0) or 0,
                        "❌ Введите целое неотрицательное число:",
                        CreateEvent.max_participants,
                        "Максимальное число участников (или «—» без ограничений):"),
    CreateEvent.max_participants: ("max_participants", lambda t: _parse_int(t, 1),
                                   "❌ Введите целое положительное число:",
                                   CreateEvent.age_min,
                                   "Минимальный возраст участников (или «—»):"),
    CreateEvent.age_min: ("age_min", lambda t: _parse_int(t, 0), "❌ Введите целое число:",
                          CreateEvent.age_max, "Максимальный возраст участников (или «—»):"),
}  # fmt: skip


@router.callback_query(F.data == "admin_create_event")
async def start_create_event(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await state.set_state(CreateEvent.title)
    await call.message.edit_text(
        "➕ <b>Создание события</b>\n\nВведите <b>название</b> события:",
        reply_markup=akbs.cancel_admin_kb(),
    )


@router.message(F.text, CreateEvent.title)
@router.message(F.text, CreateEvent.description)
@router.message(F.text, CreateEvent.start_date)
@router.message(F.text, CreateEvent.end_date)
@router.message(F.text, CreateEvent.price)
@router.message(F.text, CreateEvent.max_participants)
@router.message(F.text, CreateEvent.age_min)
async def create_event_step(message: Message, state: FSMContext, raw_state: str):
    field, parse, error, next_state, question = next(
        step for st, step in _STEPS.items() if st.state == raw_state
    )
    try:
        value = parse(message.text.strip())
    except ValueError:
        await message.answer(error, reply_markup=akbs.cancel_admin_kb())
        return
    await state.update_data(**{field: value})
    await state.set_state(next_state)
    await message.answer(question, reply_markup=akbs.cancel_admin_kb())


@router.message(F.text, CreateEvent.age_max)
async def create_event_age_max(message: Message, state: FSMContext):
    try:
        age_max = _parse_int(message.text.strip(), 0)
    except ValueError:
        await message.answer("❌ Введите целое число:", reply_markup=akbs.cancel_admin_kb())
        return
    await state.update_data(age_max=age_max)
    await state.set_state(CreateEvent.confirm)
    data = await state.get_data()
    preview = Event(**{k: data.get(k) for k in _EVENT_FIELDS})
    await message.answer(
        "📌 <b>Проверьте данные события:</b>\n\n"
        f"Название: {escape(data['title'])}\n"
        f"Описание: {escape(data.get('description') or '—')}\n"
        f"Даты: {preview.date_range}\n"
        f"Стоимость: {data['price']} ₽\n"
        f"Мест: {data.get('max_participants') or '∞'}\n"
        f"Возраст: {preview.age_range}",
        reply_markup=akbs.confirm_kb("confirm_create_event"),
    )


_EVENT_FIELDS = (
    "title",
    "description",
    "start_date",
    "end_date",
    "price",
    "max_participants",
    "age_min",
    "age_max",
)


@router.callback_query(F.data == "confirm_create_event", CreateEvent.confirm)
async def confirm_create_event(call: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    await state.clear()
    event = await events.create(session, **{k: data.get(k) for k in _EVENT_FIELDS})
    await call.answer("✅ Событие создано")
    await _events_screen(call, session, f"✅ Событие «{escape(event.title)}» создано!\n\n")


# Записи


@router.callback_query(F.data == "admin_registrations")
async def admin_registrations(call: CallbackQuery, session: AsyncSession):
    await call.answer()
    await call.message.edit_text(
        "📋 <b>Записи на события</b>\n\nВыберите событие:",
        reply_markup=akbs.admin_registrations_kb(await events.list_all(session)),
    )


@router.callback_query(F.data.regexp(r"^admin_regs_event_(\d+)$").as_("m"))
async def admin_event_regs(call: CallbackQuery, m, session: AsyncSession):
    event = await events.get(session, int(m[1]))
    regs = await registrations.list_for_event(session, int(m[1]))
    if event is None or not regs:
        await call.answer("Нет записей на это событие", show_alert=True)
        return
    await call.answer()
    await call.message.edit_text(
        f"📋 <b>Записи на «{escape(event.title)}»</b>\nВсего: {len(regs)} чел.",
        reply_markup=akbs.admin_event_regs_kb(regs),
    )


def _reg_card(reg, head: str = "") -> str:
    tg = next((i.external_id for i in reg.account.identities if i.channel == "telegram"), None)
    contact = f"@{escape(reg.account.username)}" if reg.account.username else "—"
    if tg:
        contact += f' (<a href="tg://user?id={tg}">написать</a>)'
    been = {True: "впервые", False: "уже был(а)", None: "—"}[reg.first_time]
    text = (
        f"{head}📝 <b>Запись #{reg.id}</b>\n\n"
        f"Событие: {escape(reg.event.title)}\n"
        f"Участник: {escape(reg.display_name)}\n"
        f"Возраст: {reg.age_at_start or '—'}, город: {escape(reg.city or '—')}, {been}\n"
        f"Ответственный взрослый: {escape(reg.guardian_name)}, {reg.guardian_phone}\n"
        f"Подал: {texts.SUBMITTER_LABELS.get(reg.submitted_by, reg.submitted_by)}, "
        f"заявитель {escape(reg.account.full_name)} {contact}\n"
        f"Согласие: {'есть' if reg.consent_at else 'нет'}\n"
        f"Статус: {texts.STATUS_LABELS.get(reg.status, reg.status)}\n"
        f"Дата заявки: {reg.created_at:%d.%m.%Y %H:%M}"
    )
    if reg.submitted_by != "guardian" and reg.status == RegistrationStatus.PENDING:
        text += "\n\n⚠️ Заявку подал не родитель. Свяжитесь со взрослым перед подтверждением."
    return text


@router.callback_query(F.data.regexp(r"^admin_reg_detail_(\d+)$").as_("m"))
async def admin_reg_detail(call: CallbackQuery, m, session: AsyncSession):
    reg = await registrations.get_full(session, int(m[1]))
    if reg is None:
        await call.answer("Запись не найдена", show_alert=True)
        return
    await call.answer()
    await call.message.edit_text(_reg_card(reg), reply_markup=akbs.admin_reg_manage_kb(reg))


@router.callback_query(F.data.regexp(r"^admin_reg_(confirmed|waitlist|cancelled)_(\d+)$").as_("m"))
async def admin_set_status(call: CallbackQuery, m, session: AsyncSession):
    status = RegistrationStatus(m[1])
    reg = await registrations.set_status(session, int(m[2]), status)
    if reg is None:
        await call.answer("Запись не найдена", show_alert=True)
        return
    await call.answer(texts.STATUS_LABELS[status])
    await call.message.edit_text(
        _reg_card(reg, "Заявитель получит уведомление.\n\n"),
        reply_markup=akbs.admin_reg_manage_kb(reg),
    )


# Рассылка


@router.callback_query(F.data == "admin_broadcast")
async def start_broadcast(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await state.set_state(Broadcast.text)
    await call.message.edit_text(
        "📣 <b>Рассылка всем заявителям</b>\n\n"
        "Введите текст. Он уйдет простым текстом во все мессенджеры, без форматирования.",
        reply_markup=akbs.cancel_admin_kb(),
    )


@router.message(Broadcast.text, F.text)
async def broadcast_text(message: Message, state: FSMContext):
    await state.update_data(text=message.text)
    await state.set_state(Broadcast.confirm)
    await message.answer(
        f"Предпросмотр:\n\n{escape(message.text)}\n\n<b>Отправить всем?</b>",
        reply_markup=akbs.confirm_kb("confirm_broadcast"),
    )


@router.callback_query(F.data == "confirm_broadcast", Broadcast.confirm)
async def confirm_broadcast(call: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    await state.clear()
    count = await notifications.broadcast(session, data["text"])
    await call.answer()
    await call.message.edit_text(
        f"📣 <b>Рассылка поставлена в очередь</b>\n\nСообщений: {count}. "
        "Они уйдут в течение пары минут.",
        reply_markup=akbs.admin_main_kb(),
    )
