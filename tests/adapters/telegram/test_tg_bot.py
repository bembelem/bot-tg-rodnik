"""Сценарии Telegram-бота через Dispatcher: заявка, привязка, админ, владелец данных."""

import pytest
from aiogram.methods import AnswerCallbackQuery, SendMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from tg_fake import FakeSession, TgUser, buttons_of, labels_of, texts_of

from rodnik.adapters.telegram import admin as admin_router
from rodnik.adapters.telegram import catalog, user
from rodnik.adapters.telegram.bot import create_dispatcher
from rodnik.adapters.telegram.messenger import TelegramMessenger
from rodnik.config import Settings
from rodnik.core.db import Base
from rodnik.core.models import Account, Channel, Delivery, EventKind, Registration, Submitter
from rodnik.core.services import accounts, events, linking, registrations
from rodnik.core.services.registrations import Guardian

ADMIN_ID = 1


@pytest.fixture
async def session_maker(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'db.sqlite3').as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def settings():
    return Settings(_env_file=None, BOT_TOKEN="42:TEST", ADMIN_IDS=[ADMIN_ID])


@pytest.fixture
def dp(settings, session_maker):
    yield create_dispatcher(settings, session_maker)
    # роутеры модульные и подключаются к одному диспетчеру, в тестах их отцепляем
    for router in (user.router, catalog.router, admin_router.router, user.fallback_router):
        router._parent_router = None


@pytest.fixture
async def event_id(session_maker):
    async with session_maker() as s:
        event = await events.create(s, "Летняя <смена>", max_participants=1)
        await s.commit()
        return event.id


@pytest.fixture
async def hike_id(session_maker):
    async with session_maker() as s:
        event = await events.create(s, "Поход <выходного дня>", kind=EventKind.EVENT)
        await s.commit()
        return event.id


@pytest.fixture
def parent(dp):
    return TgUser(dp, 100)


@pytest.fixture
def admin(dp):
    return TgUser(dp, ADMIN_ID, "Админ")


async def fill_shift(user: TgUser, event_id: int, who: str, name: str):
    """Заявка на смену до вопроса о родителе."""
    await user.click(f"register_event_{event_id}")
    await user.click(f"reg_who_{who}")
    await user.send(name)
    await user.send("13")
    return await user.click("reg_been_no")


async def add_past_registration(session_maker, event_kind=EventKind.SHIFT):
    """Прошлая заявка заявителя 100, чтобы бот подставил контакт и ребенка."""
    async with session_maker() as s:
        account, _ = await accounts.get_or_create(s, Channel.TELEGRAM, "100")
        past = await events.create(s, "Прошлая смена", kind=event_kind)
        await registrations.register(
            s,
            account.id,
            past.id,
            guardian=Guardian("Анна Иванова", "+79001234567"),
            submitted_by=Submitter.GUARDIAN,
            consent=True,
            participant_name="Маша Иванова",
        )
        await s.commit()


async def test_start_registers_account_and_shows_menu(parent, session_maker):
    sent = await parent.send("/start")

    assert "Добро пожаловать" in texts_of(sent)
    assert "admin_panel" not in buttons_of(sent)
    assert "my_children" not in buttons_of(sent)
    assert "my_registrations" in buttons_of(sent)
    async with session_maker() as s:
        assert await accounts.get_by_identity(s, Channel.TELEGRAM, "100") is not None


async def test_profile_has_no_children(parent):
    await parent.send("/start")
    sent = await parent.click("my_profile")

    assert "my_children" not in buttons_of(sent)
    assert "Детей" not in texts_of(sent)


async def test_admin_sees_panel(admin):
    assert "admin_panel" in buttons_of(await admin.send("/start"))


async def test_events_show_kind(parent, event_id, hike_id):
    listed = await parent.click("events_list")
    assert "Смена" in str(listed) and "Мероприятие" in str(listed)

    assert "Мероприятие" in texts_of(await parent.click(f"event_{hike_id}"))


async def test_shift_who_has_no_other_option(parent, event_id):
    sent = await parent.click(f"register_event_{event_id}")

    assert "Кто заполняет заявку?" in texts_of(sent)
    assert {"reg_who_guardian", "reg_who_participant"} <= set(buttons_of(sent))
    assert "reg_who_other" not in buttons_of(sent)


async def test_teen_submits_with_parent_contact(parent, event_id, session_maker):
    await parent.send("/start")
    asked = await fill_shift(parent, event_id, "participant", "Петя <Иванов>")
    assert "ФИО родителя" in texts_of(asked)
    assert "позвонит" in texts_of(asked)

    await parent.send("Анна Иванова")
    assert "Телефон не похож" in texts_of(await parent.send("позвоните маме"))
    summary = texts_of(await parent.send("8 900 123 45 67"))
    assert "Петя &lt;Иванов&gt;" in summary
    assert "Летняя &lt;смена&gt;" in summary
    assert "Город" not in summary

    done = await parent.click("reg_consent")

    assert "Заявка принята" in texts_of(done)
    assert "собеседование" in texts_of(done)
    assert f"register_event_{event_id}" in buttons_of(done)
    async with session_maker() as s:
        reg = await s.scalar(select(Registration))
        assert reg.participant_name == "Петя <Иванов>"
        assert reg.submitted_by == Submitter.PARTICIPANT
        assert (reg.guardian_name, reg.guardian_phone) == ("Анна Иванова", "+79001234567")
        assert (reg.age_at_start, reg.city, reg.first_time) == (13, None, True)
        assert reg.consent_at is not None
        admin_note = await s.scalar(select(Delivery).where(Delivery.external_id == "1"))
        assert "не родитель" in admin_note.text


async def test_parent_shift_saves_phone_then_prefills(parent, event_id, session_maker):
    await parent.send("/start")
    await fill_shift(parent, event_id, "guardian", "Петя Иванов")
    await parent.send("Анна Иванова")
    await parent.share_contact("+79001234567")
    await parent.click("reg_consent")

    async with session_maker() as s:
        account = await accounts.get_by_identity(s, Channel.TELEGRAM, "100")
        assert account.phone == "+79001234567"
        second = await events.create(s, "Осенняя смена")
        await s.commit()

    await parent.click(f"register_event_{second.id}")
    picked = await parent.click("reg_who_guardian")
    assert "Петя Иванов" in str(picked)
    assert "reg_name_0" in buttons_of(picked)
    await parent.click("reg_name_0")
    await parent.send("12")
    asked = await parent.click("reg_been_yes")
    assert "Анна Иванова, +79001234567" in texts_of(asked)
    assert {"reg_contact_ok", "reg_contact_edit"} <= set(buttons_of(asked))
    await parent.click("reg_contact_ok")
    await parent.click("reg_consent")

    async with session_maker() as s:
        regs = list(await s.scalars(select(Registration).order_by(Registration.id)))
        assert [r.participant_name for r in regs] == ["Петя Иванов", "Петя Иванов"]
        assert [r.guardian_phone for r in regs] == ["+79001234567", "+79001234567"]
        assert regs[1].submitted_by == Submitter.GUARDIAN
        assert (regs[1].age_at_start, regs[1].first_time) == (12, False)


async def test_parent_can_change_prefilled_contact(parent, event_id, session_maker):
    await add_past_registration(session_maker)
    await fill_shift(parent, event_id, "guardian", "Коля Иванов")
    await parent.click("reg_contact_edit")
    await parent.send("Олег Иванов")
    await parent.send("+79007654321")
    await parent.click("reg_consent")

    async with session_maker() as s:
        reg = await s.scalar(select(Registration).where(Registration.event_id == event_id))
        assert (reg.guardian_name, reg.guardian_phone) == ("Олег Иванов", "+79007654321")


async def test_bad_name_index_is_rejected(parent, event_id, session_maker):
    await parent.click(f"register_event_{event_id}")
    await parent.click("reg_who_guardian")

    sent = await parent.click("reg_name_5")

    alert = next(r for r in sent if isinstance(r, AnswerCallbackQuery))
    assert alert.show_alert


async def test_event_with_prefilled_contact(parent, hike_id, session_maker):
    await add_past_registration(session_maker)

    asked = await parent.click(f"register_event_{hike_id}")
    assert "Записать: <b>Анна Иванова, +79001234567</b>?" in texts_of(asked)
    summary = texts_of(await parent.click("reg_contact_ok"))
    assert "Поход &lt;выходного дня&gt;" in summary
    done = await parent.click("reg_consent")

    assert "Администратор свяжется с вами" in texts_of(done)
    assert "собеседование" not in texts_of(done)
    assert f"register_event_{hike_id}" not in buttons_of(done)
    async with session_maker() as s:
        reg = await s.scalar(select(Registration).where(Registration.event_id == hike_id))
        assert reg.participant_name == reg.guardian_name == "Анна Иванова"
        assert reg.submitted_by == Submitter.PARTICIPANT
        assert (reg.age_at_start, reg.city, reg.first_time) == (None, None, None)


async def test_event_manual_contact(parent, hike_id, session_maker):
    asked = await parent.click(f"register_event_{hike_id}")
    assert "ФИО" in texts_of(asked) or "отчество" in texts_of(asked)

    await parent.send("Иван <Петров>")
    summary = texts_of(await parent.send("+7 900 111-22-33"))
    assert "Иван &lt;Петров&gt;" in summary
    await parent.click("reg_consent")

    async with session_maker() as s:
        reg = await s.scalar(select(Registration))
        assert (reg.participant_name, reg.guardian_phone) == ("Иван <Петров>", "+79001112233")


async def test_my_registrations_show_kind(parent, hike_id, session_maker):
    await parent.click(f"register_event_{hike_id}")
    await parent.send("Иван Петров")
    await parent.send("+79001112233")
    await parent.click("reg_consent")
    async with session_maker() as s:
        reg_id = await s.scalar(select(Registration.id))

    assert "мероприятие" in str(await parent.click("my_registrations"))
    assert "Мероприятие" in texts_of(await parent.click(f"reg_detail_{reg_id}"))


async def test_full_event_shows_clear_error(dp, parent, event_id):
    other = TgUser(dp, 200, "Ольга")
    await fill_shift(parent, event_id, "participant", "Петя Иванов")
    await fill_shift(other, event_id, "participant", "Вася Петров")
    for applicant in (parent, other):
        await applicant.send("Анна Иванова")
        await applicant.send("+79001234567")

    await parent.click("reg_consent")
    rejected = await other.click("reg_consent")

    assert "свободных мест не осталось" in texts_of(rejected)


async def test_link_command(settings, session_maker, parent):
    async with session_maker() as s:
        main, _ = await accounts.get_or_create(s, Channel.MAX, "900")
        code = await linking.create_code(s, main.id)
        await s.commit()

    assert "Код не подошел" in texts_of(await parent.send("/link 000000"))
    assert "привязан" in texts_of(await parent.send(f"/link {code}"))

    async with session_maker() as s:
        linked = await accounts.get_by_identity(s, Channel.TELEGRAM, "100")
        assert linked.id == main.id


async def test_profile_offers_link_code(parent):
    await parent.send("/start")
    assert "link_create" in buttons_of(await parent.click("my_profile"))

    assert "/link " in texts_of(await parent.click("link_create"))


async def test_non_admin_cannot_open_panel(parent):
    await parent.send("/start")

    sent = await parent.click("admin_stats")

    assert "Статистика" not in texts_of(sent)


async def test_admin_status_change_notifies_applicant(admin, parent, event_id, session_maker):
    await fill_shift(parent, event_id, "participant", "Петя Иванов")
    await parent.send("Анна Иванова")
    await parent.send("+79001234567")
    await parent.click("reg_consent")
    async with session_maker() as s:
        reg_id = await s.scalar(select(Registration.id))

    await admin.click(f"admin_reg_confirmed_{reg_id}")

    async with session_maker() as s:
        texts = list(await s.scalars(select(Delivery.text).where(Delivery.external_id == "100")))
        assert any("подтверждена" in t for t in texts)


async def test_broadcast_goes_to_queue(admin, parent, session_maker):
    await parent.send("/start")
    await admin.click("admin_broadcast")
    await admin.send("Сбор в 9:00 <у автобуса>")

    done = await admin.click("confirm_broadcast")

    assert "Сообщений: 2" in texts_of(done)
    async with session_maker() as s:
        assert set(await s.scalars(select(Delivery.text))) == {"Сбор в 9:00 <у автобуса>"}


async def test_admin_creates_event(admin, session_maker):
    await admin.click("admin_create_event")
    for answer in ("Осенний поход", "—", "01.10.2026", "-", "0", "—", "10", "—"):
        await admin.send(answer)
    await admin.click("confirm_create_event")

    async with session_maker() as s:
        event = (await events.list_all(s))[0]
        assert (event.title, event.price, event.age_min, event.max_participants) == (
            "Осенний поход",
            0,
            10,
            None,
        )


async def test_messenger_sends_plain_text():
    session = FakeSession()
    from aiogram import Bot

    await TelegramMessenger(Bot("42:TEST", session=session)).send_text("100", "<b>текст</b>")

    (request,) = session.requests
    assert isinstance(request, SendMessage)
    assert (request.chat_id, request.text, request.parse_mode) == (100, "<b>текст</b>", None)


async def test_middleware_rolls_back_on_error(parent, session_maker, monkeypatch):

    async def boom(*args, **kwargs):
        raise RuntimeError("сбой")

    monkeypatch.setattr(user.registrations, "list_for_account", boom)
    with pytest.raises(RuntimeError):
        await parent.click("my_registrations")

    async with session_maker() as s:
        assert await s.scalar(select(Account)) is None


async def test_age_out_of_range_is_refused_on_age_step(parent, session_maker):
    async with session_maker() as s:
        event = await events.create(s, "Детская смена", age_min=8, age_max=16)
        await s.commit()
    await parent.click(f"register_event_{event.id}")
    await parent.click("reg_who_guardian")
    await parent.send("Петя Иванов")

    refused = texts_of(await parent.send("40"))
    assert "8–16 лет" in refused
    # возраст можно ввести заново, заявка продолжается
    assert "уже был" in texts_of(await parent.send("12"))


# Смена «Можно с родителями»


@pytest.fixture
async def family_id(session_maker):
    async with session_maker() as s:
        event = await events.create(s, "Семейная смена", max_participants=10, with_parents=True)
        await s.commit()
        return event.id


async def test_family_shift_two_companions(parent, family_id, session_maker):
    await parent.send("/start")
    asked = await fill_shift(parent, family_id, "guardian", "Петя Иванов")
    assert "поедут вместе с ребенком" in texts_of(asked)
    assert "reg_alone" in buttons_of(asked)

    contact = await parent.send("Анна <Иванова>, Олег Иванов")
    assert "ФИО родителя" in texts_of(contact)
    await parent.send("Анна Иванова")
    summary = texts_of(await parent.send("8 900 123 45 67"))
    assert "Едут с ребенком: Анна &lt;Иванова&gt;, Олег Иванов" in summary
    await parent.click("reg_consent")

    async with session_maker() as s:
        reg = await s.scalar(select(Registration))
        assert (reg.companion1, reg.companion2) == ("Анна <Иванова>", "Олег Иванов")
        assert reg.seats == 3

    detail = texts_of(await parent.click(f"reg_detail_{reg.id}"))
    assert "Едут с ребенком: Анна &lt;Иванова&gt;, Олег Иванов" in detail


async def test_family_shift_child_alone(parent, family_id, session_maker):
    await fill_shift(parent, family_id, "guardian", "Петя Иванов")
    await parent.click("reg_alone")
    await parent.send("Анна Иванова")
    summary = texts_of(await parent.send("8 900 123 45 67"))
    assert "Едут с ребенком" not in summary
    await parent.click("reg_consent")

    async with session_maker() as s:
        reg = await s.scalar(select(Registration))
        assert (reg.companion1, reg.companion2) == (None, None)
        assert reg.seats == 1


async def test_family_shift_rejects_bad_companions(parent, family_id):
    await fill_shift(parent, family_id, "guardian", "Петя Иванов")

    too_many = texts_of(await parent.send("Анна Иванова\nОлег Иванов\nБабушка Нина"))
    assert "не больше двух" in too_many
    assert "Анна Иванова" not in too_many
    assert "ФИО родителей" in texts_of(await parent.send("Анна, О"))

    assert "ФИО родителя" in texts_of(await parent.send("Анна Иванова"))


async def test_plain_shift_has_no_companions_step(parent, event_id):
    asked = await fill_shift(parent, event_id, "guardian", "Петя Иванов")

    assert "поедут вместе" not in texts_of(asked)
    assert "reg_alone" not in buttons_of(asked)


async def test_family_shift_marked_in_list_and_card(parent, event_id, family_id):
    listed = await parent.click("events_list")
    assert "Можно с родителями" in texts_of(listed)
    labels = labels_of(listed)
    assert "🏕 Смена: Семейная смена 👨‍👩‍👧" in labels
    assert "🏕 Смена: Летняя <смена>" in labels

    assert "Можно с родителями" in texts_of(await parent.click(f"event_{family_id}"))
    assert "Можно с родителями" not in texts_of(await parent.click(f"event_{event_id}"))


async def test_admin_command_opens_panel_with_web_link(admin, parent, settings):
    settings.WEBAPP_URL = "https://camp.example/webapp/"

    panel = await admin.send("/admin")

    assert "Панель управления" in texts_of(panel)
    assert 'href="https://camp.example/admin/"' in texts_of(panel)
    assert "admin_stats" in buttons_of(panel)
    # не админу команда панель не открывает
    assert "Панель управления лагерем" not in texts_of(await parent.send("/admin"))
