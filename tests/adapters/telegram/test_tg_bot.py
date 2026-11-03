"""Сценарии Telegram-бота через Dispatcher: заявка, привязка, админ, владелец данных."""

import pytest
from aiogram.methods import AnswerCallbackQuery, SendMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from tg_fake import FakeSession, TgUser, buttons_of, texts_of

from rodnik.adapters.telegram import admin as admin_router
from rodnik.adapters.telegram import catalog, user
from rodnik.adapters.telegram.bot import create_dispatcher
from rodnik.adapters.telegram.messenger import TelegramMessenger
from rodnik.config import Settings
from rodnik.core.db import Base
from rodnik.core.models import Account, Channel, Delivery, Registration, Submitter
from rodnik.core.services import accounts, children, events, linking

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
def parent(dp):
    return TgUser(dp, 100)


@pytest.fixture
def admin(dp):
    return TgUser(dp, ADMIN_ID, "Админ")


async def fill_until_guardian(user: TgUser, event_id: int, who: str, name: str):
    await user.click(f"register_event_{event_id}")
    await user.click(f"reg_who_{who}")
    if who == "guardian":
        await user.click("reg_manual")
    await user.send(name)
    await user.send("13")
    await user.send("Корсаков")
    return await user.click("reg_been_no")


async def test_start_registers_account_and_shows_menu(parent, session_maker):
    sent = await parent.send("/start")

    assert "Добро пожаловать" in texts_of(sent)
    assert "admin_panel" not in buttons_of(sent)
    async with session_maker() as s:
        assert await accounts.get_by_identity(s, Channel.TELEGRAM, "100") is not None


async def test_admin_sees_panel(admin):
    assert "admin_panel" in buttons_of(await admin.send("/start"))


async def test_teen_submits_with_parent_contact(parent, event_id, session_maker):
    await parent.send("/start")
    asked = await fill_until_guardian(parent, event_id, "participant", "Петя <Иванов>")
    assert "ФИО родителя" in texts_of(asked)

    await parent.send("Анна Иванова")
    assert "Телефон не похож" in texts_of(await parent.send("позвоните маме"))
    summary = texts_of(await parent.send("8 900 123 45 67"))
    assert "Петя &lt;Иванов&gt;" in summary
    assert "Летняя &lt;смена&gt;" in summary

    done = await parent.click("reg_consent")

    assert "Заявка принята" in texts_of(done)
    assert "собеседование" in texts_of(done)
    assert f"register_event_{event_id}" in buttons_of(done)
    async with session_maker() as s:
        reg = await s.scalar(select(Registration))
        assert reg.participant_name == "Петя <Иванов>"
        assert reg.submitted_by == Submitter.PARTICIPANT
        assert (reg.guardian_name, reg.guardian_phone) == ("Анна Иванова", "+79001234567")
        assert (reg.age_at_start, reg.city, reg.first_time) == (13, "Корсаков", True)
        assert reg.consent_at is not None
        admin_note = await s.scalar(select(Delivery).where(Delivery.external_id == "1"))
        assert "не родитель" in admin_note.text


async def test_parent_phone_is_saved_and_offered_next_time(parent, event_id, session_maker):
    await parent.send("/start")
    await fill_until_guardian(parent, event_id, "guardian", "Петя Иванов")
    await parent.click("reg_guardian_self")
    await parent.share_contact("+79001234567")
    await parent.click("reg_consent")

    async with session_maker() as s:
        account = await accounts.get_by_identity(s, Channel.TELEGRAM, "100")
        assert account.phone == "+79001234567"
        second = await events.create(s, "Осенняя смена")
        await s.commit()

    asked = await fill_until_guardian(parent, second.id, "guardian", "Маша Иванова")
    assert "Анна, +79001234567" in texts_of(asked)
    assert "Верно?" in texts_of(asked)
    await parent.click("reg_guardian_ok")
    await parent.click("reg_consent")

    async with session_maker() as s:
        regs = list(await s.scalars(select(Registration).order_by(Registration.id)))
        assert [r.guardian_phone for r in regs] == ["+79001234567", "+79001234567"]


async def test_full_event_shows_clear_error(dp, parent, event_id):
    other = TgUser(dp, 200, "Ольга")
    await fill_until_guardian(parent, event_id, "other", "Петя Иванов")
    await fill_until_guardian(other, event_id, "other", "Вася Петров")
    for applicant in (parent, other):
        await applicant.send("Анна Иванова")
        await applicant.send("+79001234567")

    await parent.click("reg_consent")
    rejected = await other.click("reg_consent")

    assert "свободных мест не осталось" in texts_of(rejected)


async def test_foreign_child_cannot_be_picked(settings, session_maker, parent, event_id):
    async with session_maker() as s:
        stranger, _ = await accounts.get_or_create(s, Channel.TELEGRAM, "300")
        kid = await children.add(s, stranger.id, "Чужой", "Ребенок")
        await s.commit()
    await parent.click(f"register_event_{event_id}")
    await parent.click("reg_who_guardian")

    sent = await parent.click(f"reg_child_{kid.id}")

    alert = next(r for r in sent if isinstance(r, AnswerCallbackQuery))
    assert alert.show_alert and "не найден" in alert.text
    async with session_maker() as s:
        assert await children.get_owned(s, stranger.id, kid.id) is not None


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
    await fill_until_guardian(parent, event_id, "other", "Петя Иванов")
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

    monkeypatch.setattr(user.children, "list_for_account", boom)
    with pytest.raises(RuntimeError):
        await parent.click("my_children")

    async with session_maker() as s:
        assert await s.scalar(select(Account)) is None
