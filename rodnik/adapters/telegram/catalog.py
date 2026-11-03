"""События и заявка (сценарии 5, 6 и 14 из docs/spec.md)."""

from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.adapters.telegram import kbs
from rodnik.adapters.telegram.screens import event_card, show
from rodnik.config import Settings
from rodnik.core import texts
from rodnik.core.models import Account, Submitter
from rodnik.core.services import accounts, children, events, registrations
from rodnik.core.services.registrations import Guardian, RegistrationError, normalize_phone

router = Router(name="catalog")


class RegForm(StatesGroup):
    who = State()
    child = State()
    name = State()
    age = State()
    city = State()
    been = State()
    guardian_confirm = State()
    guardian_name = State()
    guardian_phone = State()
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
    await call.message.edit_text(
        f"📅 <b>Ближайшие события ({len(active)}):</b>\n\nВыберите событие:",
        reply_markup=kbs.events_kb(active),
    )


@router.callback_query(F.data.regexp(r"^event_(\d+)$").as_("m"))
async def page_event_detail(call: CallbackQuery, m, state: FSMContext, session: AsyncSession):
    await state.clear()
    event = await events.get(session, int(m[1]))
    if event is None or not event.is_active:
        await call.answer(texts.REGISTER_ERRORS["event_inactive"], show_alert=True)
        return
    await call.answer()
    await call.message.edit_text(
        await event_card(session, event), reply_markup=kbs.event_detail_kb(event.id)
    )


# Заявка: кто подает


@router.callback_query(F.data.regexp(r"^register_event_(\d+)$").as_("m"))
async def reg_start(call: CallbackQuery, m, state: FSMContext, session: AsyncSession):
    event = await events.get(session, int(m[1]))
    if event is None or not event.is_active:
        await call.answer(texts.REGISTER_ERRORS["event_inactive"], show_alert=True)
        return
    if await events.slots_left(session, event) == 0:
        await call.answer(texts.REGISTER_ERRORS["no_slots"], show_alert=True)
        return
    await call.answer()
    await state.clear()
    await state.set_state(RegForm.who)
    await state.update_data(event_id=event.id, event_title=event.title)
    await call.message.edit_text(
        f"✍️ <b>Заявка на «{escape(event.title)}»</b>\n\nКого записываете?",
        reply_markup=kbs.who_kb(event.id),
    )


@router.callback_query(RegForm.who, F.data.in_({f"reg_who_{s.value}" for s in Submitter}))
async def reg_who(call: CallbackQuery, state: FSMContext, session: AsyncSession, account: Account):
    submitter = Submitter(call.data.removeprefix("reg_who_"))
    await state.update_data(submitted_by=submitter.value)
    await call.answer()
    if submitter == Submitter.GUARDIAN:
        kids = await children.list_for_account(session, account.id)
        await state.set_state(RegForm.child)
        hint = "Выберите ребенка из профиля или введите" if kids else "Введите"
        await call.message.edit_text(
            f"👶 {hint} имя и фамилию ребенка вручную.", reply_markup=kbs.pick_child_kb(kids)
        )
        return
    await state.set_state(RegForm.name)
    prompt = (
        "Напишите ваши <b>имя и фамилию</b>:"
        if submitter == Submitter.PARTICIPANT
        else "Напишите <b>имя и фамилию участника</b>:"
    )
    await call.message.edit_text(prompt, reply_markup=kbs.cancel_kb())


# Участник


@router.callback_query(RegForm.child, F.data.regexp(r"^reg_child_(\d+)$").as_("m"))
async def reg_pick_child(
    call: CallbackQuery, m, state: FSMContext, session: AsyncSession, account: Account
):
    child = await children.get_owned(session, account.id, int(m[1]))
    if child is None:
        await call.answer(texts.REGISTER_ERRORS["child_not_found"], show_alert=True)
        return
    await call.answer()
    await state.update_data(child_id=child.id, participant=child.full_name)
    await ask_age(call, state)


@router.callback_query(RegForm.child, F.data == "reg_manual")
async def reg_manual(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await state.set_state(RegForm.name)
    await call.message.edit_text(
        "Напишите <b>имя и фамилию ребенка</b>:", reply_markup=kbs.cancel_kb()
    )


@router.message(RegForm.name, F.text)
async def reg_name(message: Message, state: FSMContext):
    name = " ".join(message.text.split())
    if len(name) < 2:
        await message.answer("Напишите имя и фамилию участника:", reply_markup=kbs.cancel_kb())
        return
    await state.update_data(participant_name=name[:256], participant=name[:256])
    await ask_age(message, state)


# Анкета: возраст, город, был ли уже


async def ask_age(target: Message | CallbackQuery, state: FSMContext) -> None:
    await state.set_state(RegForm.age)
    await show(
        target,
        "Сколько лет будет участнику <b>на начало смены</b>? Напишите числом.",
        kbs.cancel_kb(),
    )


@router.message(RegForm.age, F.text)
async def reg_age(message: Message, state: FSMContext):
    text = message.text.strip()
    if not text.isdigit() or not 1 <= int(text) <= 99:
        await message.answer(texts.REGISTER_ERRORS["bad_age"], reply_markup=kbs.cancel_kb())
        return
    await state.update_data(age_at_start=int(text))
    await state.set_state(RegForm.city)
    await message.answer("Из какого <b>города</b> участник?", reply_markup=kbs.cancel_kb())


@router.message(RegForm.city, F.text)
async def reg_city(message: Message, state: FSMContext):
    await state.update_data(city=message.text.strip()[:128])
    await state.set_state(RegForm.been)
    await message.answer("Участник уже был в «Роднике»?", reply_markup=kbs.been_kb())


@router.callback_query(RegForm.been, F.data.in_({"reg_been_yes", "reg_been_no"}))
async def reg_been(call: CallbackQuery, state: FSMContext, account: Account):
    await call.answer()
    await state.update_data(first_time=call.data == "reg_been_no")
    data = await state.get_data()
    if data["submitted_by"] == Submitter.GUARDIAN and account.phone and account.first_name:
        await state.set_state(RegForm.guardian_confirm)
        await call.message.edit_text(
            "🧑 <b>Ответственный взрослый</b>\n\n"
            f"{escape(account.full_name)}, {account.phone}\n\nВерно?",
            reply_markup=kbs.guardian_confirm_kb(),
        )
        return
    await ask_guardian_name(call, state, account)


# Ответственный взрослый


@router.callback_query(RegForm.guardian_confirm, F.data == "reg_guardian_ok")
async def reg_guardian_ok(call: CallbackQuery, state: FSMContext, account: Account):
    await call.answer()
    await state.update_data(guardian_name=account.full_name, guardian_phone=account.phone)
    await ask_consent(call, state)


@router.callback_query(RegForm.guardian_confirm, F.data == "reg_guardian_edit")
async def reg_guardian_edit(call: CallbackQuery, state: FSMContext, account: Account):
    await call.answer()
    await ask_guardian_name(call, state, account)


async def ask_guardian_name(call: CallbackQuery, state: FSMContext, account: Account) -> None:
    data = await state.get_data()
    await state.set_state(RegForm.guardian_name)
    if data["submitted_by"] == Submitter.GUARDIAN:
        text = "Напишите <b>ФИО ответственного взрослого</b>, которому позвонит администратор:"
        self_name = account.full_name if account.first_name else None
    elif data["submitted_by"] == Submitter.PARTICIPANT:
        text = (
            "Напишите <b>ФИО родителя</b> или другого взрослого, который за вас отвечает.\n\n"
            "Администратор позвонит ему перед подтверждением заявки."
        )
        self_name = None
    else:
        text = (
            "Напишите <b>ФИО родителя</b> или другого ответственного взрослого участника.\n\n"
            "Администратор позвонит ему перед подтверждением заявки."
        )
        self_name = None
    await call.message.edit_text(text, reply_markup=kbs.guardian_self_kb(self_name))


@router.callback_query(RegForm.guardian_name, F.data == "reg_guardian_self")
async def reg_guardian_self(call: CallbackQuery, state: FSMContext, account: Account):
    await call.answer()
    await state.update_data(guardian_name=account.full_name)
    await ask_phone(call.message, state)


@router.message(RegForm.guardian_name, F.text)
async def reg_guardian_name(message: Message, state: FSMContext):
    name = " ".join(message.text.split())
    if len(name) < 2:
        await message.answer(texts.REGISTER_ERRORS["no_guardian"], reply_markup=kbs.cancel_kb())
        return
    await state.update_data(guardian_name=name[:256])
    await ask_phone(message, state)


async def ask_phone(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(RegForm.guardian_phone)
    text = "📞 <b>Телефон ответственного взрослого</b>, например +7 900 123-45-67:"
    if data["submitted_by"] == Submitter.GUARDIAN:
        # свой номер можно отправить кнопкой
        await message.answer(
            text + "\n\nИли нажмите кнопку внизу, если это ваш номер.",
            reply_markup=kbs.share_phone_kb(),
        )
    else:
        await message.answer(text, reply_markup=kbs.cancel_kb())


@router.message(RegForm.guardian_phone, F.text | F.contact)
async def reg_guardian_phone(
    message: Message, state: FSMContext, session: AsyncSession, account: Account
):
    own_contact = message.contact is not None and message.contact.user_id == message.from_user.id
    raw = message.contact.phone_number if message.contact else message.text
    phone = normalize_phone(raw)
    if phone is None:
        await message.answer(texts.REGISTER_ERRORS["bad_phone"])
        return
    data = await state.get_data()
    await state.update_data(guardian_phone=phone)
    # свой телефон запоминаем в профиле, чтобы в следующий раз подставить
    is_self = own_contact or data["guardian_name"] == account.full_name
    if data["submitted_by"] == Submitter.GUARDIAN and is_self and not account.phone:
        await accounts.set_phone(session, account, phone)
    await message.answer("Телефон записан ✅", reply_markup=ReplyKeyboardRemove())
    await ask_consent(message, state)


# Согласие и отправка


async def ask_consent(target: Message | CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(RegForm.consent)
    if data.get("first_time"):
        been = "впервые"
    else:
        been = "уже был(а)"
    text = (
        "📋 <b>Проверьте заявку</b>\n\n"
        f"Событие: {escape(data['event_title'])}\n"
        f"Участник: {escape(data['participant'])}\n"
        f"Возраст на начало смены: {data['age_at_start']}\n"
        f"Город: {escape(data['city'])}\n"
        f"В лагере: {been}\n"
        f"Ответственный взрослый: {escape(data['guardian_name'])}, {data['guardian_phone']}\n\n"
        "Нажимая «Согласен», вы даете согласие на обработку персональных данных "
        "участника и ответственного взрослого для записи в лагерь."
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
    try:
        await registrations.register(
            session,
            account.id,
            event_id,
            guardian=Guardian(data["guardian_name"], data["guardian_phone"]),
            submitted_by=Submitter(data["submitted_by"]),
            consent=True,
            child_id=data.get("child_id"),
            participant_name=None if data.get("child_id") else data["participant_name"],
            age_at_start=data["age_at_start"],
            city=data["city"],
            first_time=data["first_time"],
            admins=settings.admins,
        )
    except RegistrationError as e:
        await call.answer()
        await call.message.edit_text(
            f"❌ {escape(texts.REGISTER_ERRORS[e.reason])}",
            reply_markup=kbs.back_kb(f"event_{event_id}"),
        )
        return
    await call.answer("✅ Заявка принята")
    text = (
        "✅ <b>Заявка принята!</b>\n\n"
        f"{escape(data['participant'])} — «{escape(data['event_title'])}».\n"
        f"Статус: {texts.STATUS_LABELS['pending']}\n\n"
        f"{escape(texts.next_steps(data['first_time']))}"
    )
    await call.message.edit_text(text, reply_markup=kbs.reg_done_kb(event_id))
