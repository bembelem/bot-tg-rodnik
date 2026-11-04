"""Сценарии 1-11 из docs/spec.md через MaxBot с фейковым клиентом и SQLite."""

import pytest
from sqlalchemy import func, select

import rodnik.core.models  # noqa: F401
from rodnik.adapters.max.bot import MaxBot
from rodnik.adapters.max.updates import Incoming, Kind, User
from rodnik.config import Settings
from rodnik.core.db import Base, make_session_maker
from rodnik.core.models import (
    Channel,
    Delivery,
    EventKind,
    Registration,
    RegistrationStatus,
    Submitter,
)
from rodnik.core.services import accounts, events, linking, registrations
from rodnik.core.services.registrations import Guardian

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


@pytest.fixture
async def meetup(session_maker):
    async with session_maker() as s:
        ev = await events.create(s, "Субботник", kind=EventKind.EVENT)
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


def labels(screen):
    return [b["text"] for row in screen.rows for b in row]


async def past_registration(session_maker, user_id=PARENT):
    """Прошлая заявка на смену: из нее берутся контакт и имя ребенка."""
    async with session_maker() as s:
        acc, _ = await accounts.get_or_create(s, Channel.MAX, str(user_id), first_name="Анна")
        old = await events.create(s, "Прошлая смена")
        await registrations.register(
            s,
            acc.id,
            old.id,
            guardian=Guardian("Анна Иванова", "+79001234567"),
            submitted_by=Submitter.GUARDIAN,
            consent=True,
            participant_name="Петя Иванов",
            age_at_start=9,
        )
        await s.commit()


# 1. старт


async def test_start_registers_and_shows_menu(bot, client, session_maker):
    screen = await bot.process(Incoming(Kind.START, user(PARENT)))
    assert "Лесовичок" in screen.text
    assert {"events", "regs", "profile", "about"} <= set(payloads(screen))
    assert "kids" not in payloads(screen)
    assert not any("Мои дети" in t for t in labels(screen))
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


async def test_admin_panel_has_web_admin_link(client, session_maker):
    settings = Settings(
        _env_file=None,
        MAX_ADMIN_IDS=[ADMIN],
        ADMIN_IDS=[],
        WEBAPP_URL="https://camp.example/webapp/",
    )
    bot = MaxBot(client, settings, session_maker)

    screen = await press(bot, ADMIN, "adm")

    links = [b for row in screen.rows for b in row if b.get("type") == "link"]
    assert links == [
        {"type": "link", "text": "🌐 Веб-админка", "url": "https://camp.example/admin/"}
    ]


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
    # раздела детей больше нет
    assert "Не понял" in (await press(bot, PARENT, "kids")).text
    assert "Не понял" in (await press(bot, PARENT, "nope")).text
    assert "Не понял" in (await say(bot, PARENT, "привет")).text


# 2-3. профиль и привязка


async def test_profile_and_link_code_from_max(bot, session_maker):
    screen = await press(bot, PARENT, "profile")
    assert "Мессенджеры: MAX" in screen.text
    assert "Детей" not in screen.text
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
        code = await linking.create_code(s, tg.id)
        await s.commit()

    # в MAX заявитель уже был: его профиль сливается с телеграмным
    await say(bot, PARENT, "/start")
    screen = await say(bot, PARENT, f"/link {code.lower()}")
    assert "привязан" in screen.text
    screen = await press(bot, PARENT, "profile")
    assert "Мессенджеры: MAX, Telegram" in screen.text

    assert "Код не подошел" in (await say(bot, PARENT, f"/link {code}")).text
    assert "/link КОД" in (await say(bot, PARENT, "/link")).text


# 5. события


async def test_events_list_and_card(bot, event, meetup):
    screen = await press(bot, PARENT, "events")
    assert f"ev:{event.id}" in payloads(screen)
    assert {"Смена: 1 смена", "Мероприятие: Субботник"} <= set(labels(screen))
    card = await press(bot, PARENT, f"ev:{event.id}")
    assert card.text.startswith("Смена: 1 смена")
    assert "35 000 ₽" in card.text
    assert "0 из 10" in card.text
    card = await press(bot, PARENT, f"ev:{meetup.id}")
    assert card.text.startswith("Мероприятие: Субботник")


# 6, 14. заявка на смену


async def _count(session_maker, model, *where):
    async with session_maker() as s:
        return await s.scalar(select(func.count()).select_from(model).where(*where))


async def _last_reg(session_maker):
    async with session_maker() as s:
        return await s.scalar(select(Registration).order_by(Registration.id.desc()))


async def test_parent_registers_child_with_past_data(bot, event, session_maker):
    await past_registration(session_maker)

    screen = await press(bot, PARENT, f"reg:{event.id}")
    assert payloads(screen)[:2] == ["who:g", "who:p"]
    screen = await press(bot, PARENT, "who:g")
    # в payload индекс, а не имя
    assert payloads(screen) == ["regkid:0"]
    assert labels(screen) == ["Петя Иванов"]
    await press(bot, PARENT, "regkid:0")
    assert "Возраст" in (await say(bot, PARENT, "сто")).text
    screen = await say(bot, PARENT, "10")
    assert payloads(screen) == ["ft:0", "ft:1"]
    screen = await press(bot, PARENT, "ft:1")
    assert "Родитель: Анна Иванова, +79001234567" in screen.text
    assert payloads(screen) == ["cok", "cedit"]
    screen = await press(bot, PARENT, "cok")
    assert "Город" not in screen.text
    assert "Петя Иванов, 10 лет" in screen.text
    assert payloads(screen)[0] == "consent"
    screen = await press(bot, PARENT, "consent")
    assert "Заявка принята" in screen.text
    assert "собеседование" in screen.text
    assert f"reg:{event.id}" in payloads(screen)

    reg = await _last_reg(session_maker)
    assert reg.event_id == event.id
    assert reg.child_id is None
    assert reg.participant_name == "Петя Иванов"
    assert reg.submitted_by == Submitter.GUARDIAN
    assert (reg.age_at_start, reg.city, reg.first_time) == (10, None, True)
    assert (reg.guardian_name, reg.guardian_phone) == ("Анна Иванова", "+79001234567")
    assert reg.consent_at is not None
    assert await _count(session_maker, Delivery, Delivery.external_id == str(ADMIN)) == 1

    # того же ребенка второй раз не записать
    await press(bot, PARENT, f"reg:{event.id}")
    await press(bot, PARENT, "who:g")
    await press(bot, PARENT, "regkid:0")
    await say(bot, PARENT, "10")
    await press(bot, PARENT, "ft:0")
    await press(bot, PARENT, "cok")
    assert "уже записан" in (await press(bot, PARENT, "consent")).text


async def test_parent_changes_child_and_guardian(bot, event, session_maker):
    await past_registration(session_maker)
    await press(bot, PARENT, f"reg:{event.id}")
    await press(bot, PARENT, "who:g")
    # чужой индекс не подходит
    assert "прервалась" in (await press(bot, PARENT, "regkid:5")).text

    await press(bot, PARENT, f"reg:{event.id}")
    await press(bot, PARENT, "who:g")
    await say(bot, PARENT, "Оля Иванова")
    await say(bot, PARENT, "8")
    await press(bot, PARENT, "ft:0")
    await press(bot, PARENT, "cedit")
    await say(bot, PARENT, "Иванов Петр")
    await say(bot, PARENT, "+7 900 000-00-00")
    screen = await press(bot, PARENT, "consent")
    assert "анкету" in screen.text

    reg = await _last_reg(session_maker)
    assert (reg.participant_name, reg.first_time) == ("Оля Иванова", False)
    assert (reg.guardian_name, reg.guardian_phone) == ("Иванов Петр", "+79000000000")


async def test_teen_registers_self_with_parent_contact(bot, event, session_maker):
    await press(bot, TEEN, f"reg:{event.id}")
    screen = await press(bot, TEEN, "who:p")
    assert "ваши имя и фамилию" in screen.text
    await say(bot, TEEN, "Маша Петрова")
    await say(bot, TEEN, "15")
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


# 6. заявка на мероприятие


async def test_event_registration_with_past_contact(bot, meetup, session_maker):
    await past_registration(session_maker)
    screen = await press(bot, PARENT, f"reg:{meetup.id}")
    assert "Записать: Анна Иванова, +79001234567?" in screen.text
    assert labels(screen) == ["✅ Это я", "✏️ Другие данные"]
    screen = await press(bot, PARENT, "cok")
    assert "Мероприятие: Субботник" in screen.text
    screen = await press(bot, PARENT, "consent")
    assert "Заявка принята" in screen.text
    assert "свяжется с вами" in screen.text
    assert "собеседование" not in screen.text

    reg = await _last_reg(session_maker)
    assert reg.event_id == meetup.id
    assert reg.participant_name == "Анна Иванова"
    assert (reg.guardian_name, reg.guardian_phone) == ("Анна Иванова", "+79001234567")
    assert reg.submitted_by == Submitter.PARTICIPANT
    assert (reg.age_at_start, reg.city, reg.first_time) == (None, None, None)


async def test_event_registration_manual(bot, meetup, session_maker):
    screen = await press(bot, TEEN, f"reg:{meetup.id}")
    assert "фамилию, имя и отчество" in screen.text
    await say(bot, TEEN, "Петрова Маша")
    await say(bot, TEEN, "8 900 111-22-33")
    assert "свяжется с вами" in (await press(bot, TEEN, "consent")).text

    # с прошлым контактом можно ввести другие данные
    await press(bot, TEEN, f"reg:{meetup.id}")
    await press(bot, TEEN, "cedit")
    await say(bot, TEEN, "Петров Коля")
    await say(bot, TEEN, "+7 900 222-33-44")
    await press(bot, TEEN, "consent")

    reg = await _last_reg(session_maker)
    assert (reg.participant_name, reg.guardian_phone) == ("Петров Коля", "+79002223344")
    assert await _count(session_maker, Registration, Registration.event_id == meetup.id) == 2


# 7. мои записи


async def test_my_registrations_and_cancel(bot, event):
    await press(bot, PARENT, f"reg:{event.id}")
    await press(bot, PARENT, "who:g")
    await say(bot, PARENT, "Коля Сидоров")
    await say(bot, PARENT, "9")
    await press(bot, PARENT, "ft:1")
    await say(bot, PARENT, "Сидорова Мария")
    await say(bot, PARENT, "+7 900 000-00-00")
    await press(bot, PARENT, "consent")

    screen = await press(bot, PARENT, "regs")
    reg_payload = payloads(screen)[0]
    reg_id = reg_payload.split(":")[1]
    card = await press(bot, PARENT, reg_payload)
    assert "Ожидает" in card.text
    assert "Смена: 1 смена" in card.text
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


async def test_age_out_of_range_is_refused_on_age_step(bot, session_maker):
    async with session_maker() as s:
        kids = await events.create(s, "Детская смена", age_min=8, age_max=16)
        await s.commit()
    await press(bot, PARENT, f"reg:{kids.id}")
    await press(bot, PARENT, "who:g")
    await say(bot, PARENT, "Петя Иванов")

    refused = await say(bot, PARENT, "40")
    assert "8–16 лет" in refused.text
    # возраст можно ввести заново
    assert "уже был" in (await say(bot, PARENT, "12")).text


# 6. смена с родителями


@pytest.fixture
async def family_shift(session_maker):
    async with session_maker() as s:
        ev = await events.create(s, "3 смена", max_participants=10, with_parents=True)
        await s.commit()
        return ev


async def _to_companions(bot, event_id):
    await press(bot, PARENT, f"reg:{event_id}")
    await press(bot, PARENT, "who:g")
    await say(bot, PARENT, "Петя Иванов")
    await say(bot, PARENT, "10")
    return await press(bot, PARENT, "ft:1")


async def test_shift_with_parents_two_companions(bot, family_shift, session_maker):
    screen = await _to_companions(bot, family_shift.id)
    assert "ФИО родителей" in screen.text
    assert payloads(screen) == ["alone"]
    assert labels(screen) == ["Ребенок едет один"]
    assert "не больше двух" in (await say(bot, PARENT, "Анна Иванова, Петр Иванов, Бабушка")).text
    assert "хотя бы 2" in (await say(bot, PARENT, "Анна Иванова, П")).text
    screen = await say(bot, PARENT, "Анна Иванова, Петр Иванов")
    assert "ФИО родителя" in screen.text
    await say(bot, PARENT, "Анна Иванова")
    screen = await say(bot, PARENT, "+7 900 000-00-00")
    assert "Едут с ребенком: Анна Иванова, Петр Иванов" in screen.text
    assert "Заявка принята" in (await press(bot, PARENT, "consent")).text

    reg = await _last_reg(session_maker)
    assert (reg.companion1, reg.companion2) == ("Анна Иванова", "Петр Иванов")
    assert reg.seats == 3

    card = await press(bot, PARENT, f"myreg:{reg.id}")
    assert "Едут с ребенком: Анна Иванова, Петр Иванов" in card.text


async def test_shift_with_parents_newline_and_alone(bot, family_shift, session_maker):
    await _to_companions(bot, family_shift.id)
    await say(bot, PARENT, "Анна Иванова\nПетр Иванов")
    await say(bot, PARENT, "Анна Иванова")
    screen = await say(bot, PARENT, "+7 900 000-00-00")
    assert "Едут с ребенком: Анна Иванова, Петр Иванов" in screen.text

    await _to_companions(bot, family_shift.id)
    await press(bot, PARENT, "alone")
    await say(bot, PARENT, "Анна Иванова")
    screen = await say(bot, PARENT, "+7 900 000-00-00")
    assert "Едут с ребенком" not in screen.text
    await press(bot, PARENT, "consent")

    reg = await _last_reg(session_maker)
    assert reg.companions == []
    card = await press(bot, PARENT, f"myreg:{reg.id}")
    assert "Едут с ребенком" not in card.text


async def test_regular_shift_has_no_companions_step(bot, event):
    screen = await _to_companions(bot, event.id)
    assert "ФИО родителей" not in screen.text
    assert "alone" not in payloads(screen)
    assert "прервалась" in (await press(bot, PARENT, "alone")).text


async def test_with_parents_mark_in_list_and_card(bot, event, family_shift):
    screen = await press(bot, PARENT, "events")
    assert "Смена: 3 смена (👨‍👩‍👧 Можно с родителями)" in labels(screen)
    assert "Смена: 1 смена" in labels(screen)
    assert "Можно с родителями" in (await press(bot, PARENT, f"ev:{family_shift.id}")).text
    assert "Можно с родителями" not in (await press(bot, PARENT, f"ev:{event.id}")).text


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
