"""События и заявка (сценарии 5, 6 и 14 из docs/spec.md)."""

from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.adapters.telegram import kbs, stickers
from rodnik.adapters.telegram.screens import WITH_PARENTS, event_card, show
from rodnik.config import Settings
from rodnik.core import texts
from rodnik.core.models import Account, EventKind, Submitter
from rodnik.core.services import accounts, events, registrations
from rodnik.core.services.registrations import (
    Guardian,
    RegistrationError,
    full_name,
    normalize_phone,
)

router = Router(name="catalog")

# сколько детей из прошлых заявок показывать кнопками
MAX_NAME_BUTTONS = 10


class RegForm(StatesGroup):
    who = State()
    name = State()
    age = State()
    been = State()
    companions = State()
    contact_confirm = State()
    contact_name = State()
    contact_phone = State()
    consent = State()


# События


@router.callback_query(F.data == "events_list")
async def page_events_list(call: CallbackQuery, state: FSMContext, session: AsyncSession):
    await state.clear()
    await call.answer()
    active = await events.list_active(session)
    if not active:
        await call.message.edit_text(
            "📅 <b>Пока нет активных событий.</b>\n\nЗаходите позже!",
            reply_markup=kbs.back_kb("home"),
        )
        return
    legend = f"\n\n{WITH_PARENTS}" if any(e.with_parents for e in active) else ""
    await call.message.edit_text(
        f"📅 <b>Ближайшие события ({len(active)}):</b>\n\nВыберите событие:{legend}",
        reply_markup=kbs.events_kb(active),
    )


@router.callback_query(F.data.regexp(r"^event_(\d+)$").as_("m"))
async def page_event_detail(
    call: CallbackQuery,
    m,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
):
    await state.clear()
    event = await events.get(session, int(m[1]))
    if event is None or not event.is_active:
        await call.answer(texts.REGISTER_ERRORS["event_inactive"], show_alert=True)
        return
    await call.answer()
    await call.message.edit_text(
        await event_card(session, event),
        reply_markup=kbs.event_detail_kb(event.id, settings.WEBAPP_URL),
    )


# Начало заявки


@router.callback_query(F.data.regexp(r"^register_event_(\d+)$").as_("m"))
async def reg_start(
    call: CallbackQuery, m, state: FSMContext, session: AsyncSession, account: Account
):
    event = await events.get(session, int(m[1]))
    if event is None or not event.is_active:
        await call.answer(texts.REGISTER_ERRORS["event_inactive"], show_alert=True)
        return
    if await events.slots_left(session, event) == 0:
        await call.answer(texts.REGISTER_ERRORS["no_slots"], show_alert=True)
        return
    await call.answer()
    await state.clear()
    await state.update_data(
        event_id=event.id,
        event_title=event.title,
        shift=event.is_shift,
        with_parents=event.is_shift and event.with_parents,
        companions=[],
    )
    if event.is_shift:
        await state.set_state(RegForm.who)
        await call.message.edit_text(
            f"✍️ <b>Заявка на смену «{escape(event.title)}»</b>\n\nКто заполняет заявку?",
            reply_markup=kbs.who_kb(event.id),
        )
        return
    # на мероприятие записывается сам человек
    await state.update_data(submitted_by=Submitter.PARTICIPANT.value)
    await ask_contact(call, state, session, account)


@router.callback_query(RegForm.who, F.data.in_({"reg_who_guardian", "reg_who_participant"}))
async def reg_who(call: CallbackQuery, state: FSMContext, session: AsyncSession, account: Account):
    submitter = Submitter(call.data.removeprefix("reg_who_"))
    await state.update_data(submitted_by=submitter.value)
    await call.answer()
    await state.set_state(RegForm.name)
    if submitter == Submitter.PARTICIPANT:
        await call.message.edit_text(
            "Напишите ваши <b>имя и фамилию</b>:", reply_markup=kbs.cancel_kb()
        )
        return
    names = (await registrations.past_participants(session, account.id))[:MAX_NAME_BUTTONS]
    # в callback только индекс: имя может не влезть в 64 байта
    await state.update_data(names=names)
    hint = "Выберите ребенка из прошлых заявок или напишите" if names else "Напишите"
    await call.message.edit_text(
        f"👶 {hint} <b>имя и фамилию ребенка</b>:", reply_markup=kbs.pick_name_kb(names)
    )


# Участник смены


@router.callback_query(RegForm.name, F.data.regexp(r"^reg_name_(\d+)$").as_("m"))
async def reg_pick_name(call: CallbackQuery, m, state: FSMContext):
    names = (await state.get_data()).get("names") or []
    index = int(m[1])
    if index >= len(names):
        await call.answer("Напишите имя и фамилию текстом", show_alert=True)
        return
    await call.answer()
    await state.update_data(participant_name=names[index])
    await ask_age(call, state)


@router.message(RegForm.name, F.text)
async def reg_name(message: Message, state: FSMContext):
    name = full_name(message.text)
    if name is None:
        await message.answer(texts.NAME_HINT, reply_markup=kbs.cancel_kb())
        return
    await state.update_data(participant_name=name)
    await ask_age(message, state)


# Анкета смены: возраст, был ли уже


async def ask_age(target: Message | CallbackQuery, state: FSMContext) -> None:
    await state.set_state(RegForm.age)
    await show(
        target,
        "Сколько лет будет участнику <b>на начало смены</b>? Напишите числом.",
        kbs.cancel_kb(),
    )


@router.message(RegForm.age, F.text)
async def reg_age(message: Message, state: FSMContext, session: AsyncSession):
    text = message.text.strip()
    if not text.isdigit() or not 1 <= int(text) <= 99:
        await message.answer(texts.REGISTER_ERRORS["bad_age"], reply_markup=kbs.cancel_kb())
        return
    event = await events.get(session, (await state.get_data())["event_id"])
    if event is not None and not event.fits_age(int(text)):
        await message.answer(
            f"❌ {escape(texts.age_out_of_range(event))}\n\n"
            "Если ошиблись, напишите возраст еще раз.",
            reply_markup=kbs.cancel_kb(),
        )
        return
    await state.update_data(age_at_start=int(text))
    await state.set_state(RegForm.been)
    await message.answer("Участник уже был в «Роднике»?", reply_markup=kbs.been_kb())


@router.callback_query(RegForm.been, F.data.in_({"reg_been_yes", "reg_been_no"}))
async def reg_been(call: CallbackQuery, state: FSMContext, session: AsyncSession, account: Account):
    await call.answer()
    await state.update_data(first_time=call.data == "reg_been_no")
    if (await state.get_data()).get("with_parents"):
        await state.set_state(RegForm.companions)
        await call.message.edit_text(
            "👨‍👩‍👧 На этой смене родитель едет вместе с ребенком.\n\n"
            "<b>Поедет ли второй родитель?</b> Напишите его ФИО "
            "или нажмите «Только один родитель».",
            reply_markup=kbs.companions_kb(),
        )
        return
    await ask_contact(call, state, session, account)


# Родители, которые едут с ребенком (смена with_parents)


@router.callback_query(RegForm.companions, F.data == "reg_alone")
async def reg_alone(
    call: CallbackQuery, state: FSMContext, session: AsyncSession, account: Account
):
    await call.answer()
    await state.update_data(companions=[])
    await ask_contact(call, state, session, account)


@router.message(RegForm.companions, F.text)
async def reg_companions(
    message: Message, state: FSMContext, session: AsyncSession, account: Account
):
    name = full_name(message.text)
    if name is None:
        await message.answer(
            "Напишите фамилию и имя второго родителя буквами или нажмите «Только один родитель».",
            reply_markup=kbs.companions_kb(),
        )
        return
    await state.update_data(companions=[name])
    await ask_contact(message, state, session, account)


# Контакт: родитель для смены, сам участник для мероприятия


async def ask_contact(
    target: Message | CallbackQuery, state: FSMContext, session: AsyncSession, account: Account
) -> None:
    data = await state.get_data()
    kind = EventKind.SHIFT if data["shift"] else EventKind.EVENT
    last = await registrations.last_contact(session, account.id, kind)
    if last is None:
        await ask_contact_name(target, state)
        return
    await state.update_data(last_name=last.name, last_phone=last.phone)
    await state.set_state(RegForm.contact_confirm)
    contact = f"{escape(last.name)}, {last.phone}"
    if data["shift"]:
        text = f"🧑 <b>Родитель</b>\n\n{contact}\n\nВерно?"
        if data["submitted_by"] == Submitter.PARTICIPANT:
            text += "\n\nАдминистратор позвонит родителю перед подтверждением заявки."
    else:
        text = f"Записать: <b>{contact}</b>?"
    await show(target, text, kbs.contact_confirm_kb(data["shift"]))


@router.callback_query(RegForm.contact_confirm, F.data == "reg_contact_ok")
async def reg_contact_ok(call: CallbackQuery, state: FSMContext):
    await call.answer()
    data = await state.get_data()
    await state.update_data(contact_name=data["last_name"], contact_phone=data["last_phone"])
    await ask_consent(call, state)


@router.callback_query(RegForm.contact_confirm, F.data == "reg_contact_edit")
async def reg_contact_edit(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await ask_contact_name(call, state)


async def ask_contact_name(target: Message | CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(RegForm.contact_name)
    if not data["shift"]:
        text = "Напишите ваши <b>фамилию, имя и отчество</b>:"
    elif data["submitted_by"] == Submitter.PARTICIPANT:
        text = (
            "Напишите <b>ФИО родителя</b> или другого взрослого, который за вас отвечает.\n\n"
            "Администратор позвонит ему перед подтверждением заявки."
        )
    else:
        text = "Напишите <b>ФИО родителя</b>, которому позвонит администратор:"
    await show(target, text, kbs.cancel_kb())


@router.message(RegForm.contact_name, F.text)
async def reg_contact_name(message: Message, state: FSMContext):
    name = full_name(message.text)
    if name is None:
        await message.answer(texts.NAME_HINT, reply_markup=kbs.cancel_kb())
        return
    await state.update_data(contact_name=name)
    data = await state.get_data()
    await state.set_state(RegForm.contact_phone)
    if not data["shift"]:
        text = "📞 <b>Ваш телефон</b>, например +7 900 123-45-67:"
    else:
        text = "📞 <b>Телефон родителя</b>, например +7 900 123-45-67:"
    if data["submitted_by"] == Submitter.PARTICIPANT and data["shift"]:
        await message.answer(text, reply_markup=kbs.cancel_kb())
        return
    # свой номер можно отправить кнопкой
    await message.answer(
        text + "\n\nИли нажмите кнопку внизу, если это ваш номер.",
        reply_markup=kbs.share_phone_kb(),
    )


@router.message(RegForm.contact_phone, F.text | F.contact)
async def reg_contact_phone(
    message: Message, state: FSMContext, session: AsyncSession, account: Account
):
    own_contact = message.contact is not None and message.contact.user_id == message.from_user.id
    raw = message.contact.phone_number if message.contact else message.text
    phone = normalize_phone(raw)
    if phone is None:
        await message.answer(texts.REGISTER_ERRORS["bad_phone"])
        return
    data = await state.get_data()
    await state.update_data(contact_phone=phone)
    # свой телефон запоминаем в профиле
    is_self = own_contact or data["contact_name"] == account.full_name
    if data["submitted_by"] == Submitter.GUARDIAN and is_self and not account.phone:
        await accounts.set_phone(session, account, phone)
    await message.answer("Телефон записан ✅", reply_markup=ReplyKeyboardRemove())
    await ask_consent(message, state)


# Согласие и отправка


def going_with_child(data: dict) -> list[str]:
    """На семейной смене едет родитель из контакта и второй, если указан."""
    if not data.get("with_parents"):
        return []
    return [data["contact_name"], *(data.get("companions") or [])]


async def ask_consent(target: Message | CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(RegForm.consent)
    contact = f"{escape(data['contact_name'])}, {data['contact_phone']}"
    if data["shift"]:
        been = "впервые" if data["first_time"] else "уже был(а)"
        companions = going_with_child(data)
        going = f"Едут с ребенком: {escape(', '.join(companions))}\n" if companions else ""
        text = (
            "📋 <b>Проверьте заявку</b>\n\n"
            f"Смена: {escape(data['event_title'])}\n"
            f"Участник: {escape(data['participant_name'])}\n"
            f"Возраст на начало смены: {data['age_at_start']}\n"
            f"В лагере: {been}\n"
            f"Родитель: {contact}\n"
            f"{going}\n"
            "Нажимая «Согласен», вы даете согласие на обработку персональных данных "
            "участника и родителя для записи в лагерь."
        )
    else:
        text = (
            "📋 <b>Проверьте заявку</b>\n\n"
            f"Мероприятие: {escape(data['event_title'])}\n"
            f"Участник: {contact}\n\n"
            "Нажимая «Согласен», вы даете согласие на обработку персональных данных "
            "для записи на мероприятие."
        )
    await show(target, text, kbs.consent_kb())


@router.callback_query(RegForm.consent, F.data == "reg_consent")
async def reg_submit(
    call: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    account: Account,
    settings: Settings,
):
    data = await state.get_data()
    await state.clear()
    event_id = data["event_id"]
    shift = data["shift"]
    participant = data["participant_name"] if shift else data["contact_name"]
    try:
        await registrations.register(
            session,
            account.id,
            event_id,
            guardian=Guardian(data["contact_name"], data["contact_phone"]),
            submitted_by=Submitter(data["submitted_by"]),
            consent=True,
            participant_name=participant,
            age_at_start=data.get("age_at_start"),
            first_time=data.get("first_time"),
            companions=going_with_child(data),
            admins=settings.admins,
        )
    except RegistrationError as e:
        await call.answer()
        await call.message.answer_sticker(sticker=stickers.ERROR)
        await call.message.edit_text(
            f"❌ {escape(texts.REGISTER_ERRORS[e.reason])}",
            reply_markup=kbs.back_kb(f"event_{event_id}"),
        )
        return
    await call.answer("✅ Заявка принята")
    await call.message.answer_sticker(sticker=stickers.SUCCESS)
    if shift:
        after = escape(texts.next_steps(data["first_time"]))
    else:
        after = "Администратор свяжется с вами."
    text = (
        "✅ <b>Заявка принята!</b>\n\n"
        f"{escape(participant)}, «{escape(data['event_title'])}».\n"
        f"Статус: {texts.STATUS_LABELS['pending']}\n\n"
        f"{after}"
    )
    await call.message.edit_text(text, reply_markup=kbs.reg_done_kb(event_id, shift))
