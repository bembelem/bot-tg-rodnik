"""Сценарии 1-11 из docs/spec.md через MaxBot с фейковым клиентом и SQLite."""

import pytest
from sqlalchemy import func, select

import rodnik.core.models  # noqa: F401
from rodnik.adapters.max.bot import MaxBot
from rodnik.adapters.max.updates import Incoming, Kind, User
from rodnik.config import Settings
from rodnik.core.db import Base, make_session_maker
from rodnik.core.models import Channel, Delivery, Registration, RegistrationStatus, Submitter
from rodnik.core.services import accounts, children, events, linking

ADMIN = 1
PARENT = 42
TEEN = 77


class FakeClient:
    def __init__(self) -> None:
        self.sent: list[tuple[int, dict]] = []
        self.answers: list[tuple[str, dict]] = []

    async def send_message(self, user_id, body):
        self.sent.append((user_id, body))
        return {"message": {"body": {"mid": "m"}}}

    async def answer_callback(self, callback_id, body=None, notification=None):
        self.answers.append((callback_id, body))
        return {"success": True}


@pytest.fixture
async def session_maker(tmp_path):
    maker = make_session_maker(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    async with maker.kw["bind"].begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield maker
    await maker.kw["bind"].dispose()


@pytest.fixture
def client():
    return FakeClient()


@pytest.fixture
def bot(client, session_maker):
    settings = Settings(_env_file=None, MAX_ADMIN_IDS=[ADMIN], ADMIN_IDS=[], WEBAPP_URL="")
    return MaxBot(client, settings, session_maker)


@pytest.fixture
async def event(session_maker):
    async with session_maker() as s:
        ev = await events.create(s, "1 смена", price=35000, max_participants=10)
        await s.commit()
        return ev


def user(user_id: int) -> User:
    return User(user_id, first_name="Анна" if user_id == PARENT else "Тест", last_name="Иванова")


async def say(bot, user_id, text):
    return await bot.process(Incoming(Kind.TEXT, user(user_id), text=text))


async def press(bot, user_id, payload):
    return await bot.process(
        Incoming(Kind.CALLBACK, user(user_id), payload=payload, callback_id=f"cb.{payload}")
    )


def payloads(screen):
    return [b.get("payload") for row in screen.rows for b in row]


# 1. старт


async def test_start_registers_and_shows_menu(bot, client, session_maker):
    screen = await bot.process(Incoming(Kind.START, user(PARENT)))
    assert "Лесовичок" in screen.text
    assert {"events", "kids", "regs", "profile", "about"} <= set(payloads(screen))
    assert "adm" not in payloads(screen)
    # ответ на текст и «Начать» новым сообщением в личку
    assert client.sent[0][0] == PARENT
    assert client.sent[0][1]["attachments"][0]["type"] == "inline_keyboard"

    screen = await say(bot, PARENT, "/start")
    assert "С возвращением" in screen.text
    async with session_maker() as s:
        acc = await accounts.get_by_identity(s, Channel.MAX, str(PARENT))
        assert acc.first_name == "Анна"


async def test_admin_sees_panel(bot):
    screen = await say(bot, ADMIN, "/start")
    assert "adm" in payloads(screen)


async def test_webapp_link_button(client, session_maker):
    settings = Settings(_env_file=None, WEBAPP_URL="https://example.test/webapp/")
    screen = await MaxBot(client, settings, session_maker).process(
        Incoming(Kind.START, user(PARENT))
    )
    links = [b for row in screen.rows for b in row if b["type"] == "link"]
    assert links[0]["url"] == "https://example.test/webapp/"


async def test_callback_edits_same_message(bot, client):
    await press(bot, PARENT, "about")
    assert client.answers[0][0] == "cb.about"
    assert "Что хотите узнать" in client.answers[0][1]["text"]


async def test_unknown_payload_and_text(bot):
    assert "Не понял" in (await press(bot, PARENT, "kid:abc")).text
    assert "Не понял" in (await press(bot, PARENT, "nope")).text
    assert "Не понял" in (await say(bot, PARENT, "привет")).text


# 2-3. профиль и привязка


async def test_profile_and_link_code_from_max(bot, session_maker):
    screen = await press(bot, PARENT, "profile")
    assert "Мессенджеры: MAX" in screen.text
    screen = await press(bot, PARENT, "linkcode")
    code = screen.text.split("/link ")[1].split()[0]

    async with session_maker() as s:
        assert await linking.redeem_code(s, code, Channel.TELEGRAM, "500") == "linked"
        await s.commit()
    screen = await press(bot, PARENT, "profile")
    assert "Мессенджеры: MAX, Telegram" in screen.text


async def test_link_from_telegram_code(bot, session_maker):
    async with session_maker() as s:
        tg, _ = await accounts.get_or_create(s, Channel.TELEGRAM, "500", first_name="Анна")
        await children.add(s, tg.id, "Петя", "Иванов")
        code = await linking.create_code(s, tg.id)
        await s.commit()

    # в MAX заявитель уже был: его профиль сливается с телеграмным
    await say(bot, PARENT, "/start")
    screen = await say(bot, PARENT, f"/link {code.lower()}")
    assert "привязан" in screen.text
    screen = await press(bot, PARENT, "kids")
    assert "kid:" in payloads(screen)[0]

    assert "Код не подошел" in (await say(bot, PARENT, f"/link {code}")).text
    assert "/link КОД" in (await say(bot, PARENT, "/link")).text


# 4. дети


async def test_add_view_delete_child(bot, session_maker):
    await press(bot, PARENT, "kidadd")
    await say(bot, PARENT, "Петя")
    await say(bot, PARENT, "Иванов")
    assert "Не похоже на дату" in (await say(bot, PARENT, "32.13.2015")).text
    await say(bot, PARENT, "15.03.2015")
    screen = await say(bot, PARENT, "—")
    assert "Ребенок добавлен" in screen.text
    kid_payload = payloads(screen)[0]

    card = await press(bot, PARENT, kid_payload)
    assert "15.03.2015" in card.text
    child_id = kid_payload.split(":")[1]

    # чужой ребенок не открывается и не удаляется
    assert "не найден" in (await press(bot, TEEN, f"kid:{child_id}")).text
    assert "не найден" in (await press(bot, TEEN, f"kiddelok:{child_id}")).text

    await press(bot, PARENT, f"kiddel:{child_id}")
    assert "Удалено" in (await press(bot, PARENT, f"kiddelok:{child_id}")).text


# 5. события


async def test_events_list_and_card(bot, event):
    screen = await press(bot, PARENT, "events")
    assert payloads(screen)[0] == f"ev:{event.id}"
    card = await press(bot, PARENT, f"ev:{event.id}")
    assert "35 000 ₽" in card.text
    assert "0 из 10" in card.text


# 6, 14. заявка


async def _count(session_maker, model, *where):
    async with session_maker() as s:
        return await s.scalar(select(func.count()).select_from(model).where(*where))


async def test_parent_registers_own_child(bot, event, session_maker):
    async with session_maker() as s:
        acc, _ = await accounts.get_or_create(s, Channel.MAX, str(PARENT), first_name="Анна")
        acc.phone = "+79001234567"
        kid = await children.add(s, acc.id, "Петя", "Иванов")
        await s.commit()

    await press(bot, PARENT, f"reg:{event.id}")
    screen = await press(bot, PARENT, "who:g")
    assert f"regkid:{kid.id}" in payloads(screen)
    await press(bot, PARENT, f"regkid:{kid.id}")
    assert "Возраст" in (await say(bot, PARENT, "сто")).text
    await say(bot, PARENT, "10")
    await say(bot, PARENT, "Южно-Сахалинск")
    screen = await press(bot, PARENT, "ft:1")
    assert "Верно?" in screen.text
    await press(bot, PARENT, "gok")
    await press(bot, PARENT, "pok")
    screen = await press(bot, PARENT, "consent")
    assert "Заявка принята" in screen.text
    assert "собеседование" in screen.text
    assert f"reg:{event.id}" in payloads(screen)

    async with session_maker() as s:
        reg = await s.scalar(select(Registration))
        assert reg.child_id == kid.id
        assert reg.submitted_by == Submitter.GUARDIAN
        assert (reg.age_at_start, reg.city, reg.first_time) == (10, "Южно-Сахалинск", True)
        assert reg.guardian_phone == "+79001234567"
        assert reg.consent_at is not None
    assert await _count(session_maker, Delivery, Delivery.external_id == str(ADMIN)) == 1

    # того же ребенка второй раз не записать
    await press(bot, PARENT, f"reg:{event.id}")
    await press(bot, PARENT, "who:g")
    await press(bot, PARENT, f"regkid:{kid.id}")
    await say(bot, PARENT, "10")
    await say(bot, PARENT, "Корсаков")
    await press(bot, PARENT, "ft:0")
    await press(bot, PARENT, "gok")
    await press(bot, PARENT, "pok")
    assert "уже записан" in (await press(bot, PARENT, "consent")).text


async def test_teen_registers_self_with_parent_contact(bot, event, session_maker):
    await press(bot, TEEN, f"reg:{event.id}")
    await press(bot, TEEN, "who:p")
    await say(bot, TEEN, "Маша Петрова")
    await say(bot, TEEN, "15")
    await say(bot, TEEN, "Корсаков")
    screen = await press(bot, TEEN, "ft:0")
    assert "позвонит" in screen.text
    await say(bot, TEEN, "Петрова Ольга Ивановна")
    assert "не похож" in (await say(bot, TEEN, "12345")).text
    screen = await say(bot, TEEN, "8 (900) 111-22-33")
    assert payloads(screen)[0] == "consent"
    assert "Заявка принята" in (await press(bot, TEEN, "consent")).text

    async with session_maker() as s:
        reg = await s.scalar(select(Registration))
        assert reg.participant_name == "Маша Петрова"
        assert reg.submitted_by == Submitter.PARTICIPANT
        assert reg.guardian_phone == "+79001112233"
        assert reg.first_time is False
        admin_text = await s.scalar(select(Delivery.text))
    assert "Свяжитесь со взрослым" in admin_text


async def test_other_button_resets_form(bot, event):
    await press(bot, PARENT, f"reg:{event.id}")
    await press(bot, PARENT, "events")
    assert "прервалась" in (await press(bot, PARENT, "who:g")).text
    assert "прервалась" in (await press(bot, PARENT, "consent")).text


async def test_no_slots(bot, session_maker):
    async with session_maker() as s:
        ev = await events.create(s, "Полная", max_participants=0)
        await s.commit()
    assert "мест больше нет" in (await press(bot, PARENT, f"reg:{ev.id}")).text


# 7. мои записи


async def test_my_registrations_and_cancel(bot, event):
    await press(bot, PARENT, f"reg:{event.id}")
    await press(bot, PARENT, "who:o")
    await say(bot, PARENT, "Коля Сидоров")
    await say(bot, PARENT, "9")
    await say(bot, PARENT, "Холмск")
    await press(bot, PARENT, "ft:1")
    # подает не родитель: взрослого вводят вручную, без подстановки из профиля
    await say(bot, PARENT, "Сидорова Мария")
    await say(bot, PARENT, "+7 900 000-00-00")
    await press(bot, PARENT, "consent")

    screen = await press(bot, PARENT, "regs")
    reg_payload = payloads(screen)[0]
    reg_id = reg_payload.split(":")[1]
    assert "Ожидает" in (await press(bot, PARENT, reg_payload)).text
    # чужую запись не отменить
    assert "не найдена" in (await press(bot, TEEN, f"regcancel:{reg_id}")).text
    screen = await press(bot, PARENT, f"regcancel:{reg_id}")
    assert "Запись отменена" in screen.text
    assert "Активных записей нет" in screen.text


# 8-11. админ


async def test_admin_only(bot):
    assert "Нет доступа" in (await press(bot, PARENT, "adm:stats")).text
    assert "Нет доступа" in (await press(bot, PARENT, "adm:bcok")).text


async def test_admin_stats(bot):
    await say(bot, PARENT, "/start")
    screen = await press(bot, ADMIN, "adm:stats")
    assert "всего 2" in screen.text


async def test_admin_creates_toggles_deletes_event(bot, session_maker):
    await press(bot, ADMIN, "adm:evnew")
    await say(bot, ADMIN, "2 смена")
    await say(bot, ADMIN, "Для детей")
    assert "Не понял даты" in (await say(bot, ADMIN, "завтра")).text
    await say(bot, ADMIN, "19.07.2026 - 02.08.2026")
    await say(bot, ADMIN, "35000")
    assert "целое число" in (await say(bot, ADMIN, "много")).text
    await say(bot, ADMIN, "30")
    await say(bot, ADMIN, "7")
    screen = await say(bot, ADMIN, "—")
    assert "Создать событие?" in screen.text
    screen = await press(bot, ADMIN, "adm:evok")
    assert "2 смена (активно)" in screen.text

    async with session_maker() as s:
        ev = (await events.list_all(s))[0]
        assert (ev.max_participants, ev.age_min, ev.age_max, ev.price) == (30, 7, None, 35000)

    screen = await press(bot, ADMIN, f"adm:evtg:{ev.id}")
    assert "выключено" in screen.text
    assert "не найдено" in (await press(bot, PARENT, f"ev:{ev.id}")).text
    await press(bot, ADMIN, f"adm:evdel:{ev.id}")
    assert "удалено" in (await press(bot, ADMIN, f"adm:evdelok:{ev.id}")).text


async def test_admin_sets_status_and_parent_notified(bot, event, session_maker):
    await test_teen_registers_self_with_parent_contact(bot, event, session_maker)
    screen = await press(bot, ADMIN, f"adm:regsev:{event.id}")
    reg_payload = payloads(screen)[0]
    reg_id = reg_payload.split(":")[2]
    assert "Свяжитесь со взрослым" in (await press(bot, ADMIN, reg_payload)).text
    screen = await press(bot, ADMIN, f"adm:st:{reg_id}:confirmed")
    assert "Подтверждена" in screen.text
    assert "Не понял" in (await press(bot, ADMIN, f"adm:st:{reg_id}:bogus")).text

    async with session_maker() as s:
        reg = await s.get(Registration, int(reg_id))
        assert reg.status == RegistrationStatus.CONFIRMED
    assert await _count(session_maker, Delivery, Delivery.external_id == str(TEEN)) == 1


async def test_admin_broadcast(bot, session_maker):
    await say(bot, PARENT, "/start")
    await press(bot, ADMIN, "adm:bc")
    screen = await say(bot, ADMIN, "Сбор в субботу")
    assert "Предпросмотр" in screen.text
    screen = await press(bot, ADMIN, "adm:bcok")
    assert "очередь сообщений: 2" in screen.text
    assert await _count(session_maker, Delivery, Delivery.text == "Сбор в субботу") == 2


async def test_run_survives_unreachable_max_on_start(session_maker, monkeypatch):
    """Если MAX недоступен при старте, бот не роняет процесс, а переходит к polling."""
    from rodnik.adapters.max import bot as max_bot

    class Unreachable(FakeClient):
        async def get_me(self):
            raise OSError("timeout")

    polled = []

    async def fake_poll(self):
        polled.append(True)

    monkeypatch.setattr(max_bot.MaxBot, "poll", fake_poll)
    settings = Settings(_env_file=None, MAX_ADMIN_IDS=[], ADMIN_IDS=[])

    await max_bot.run(settings, session_maker, Unreachable())

    assert polled == [True]
