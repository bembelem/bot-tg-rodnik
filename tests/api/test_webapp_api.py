import hashlib
import hmac
import json
import urllib.parse

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from rodnik.api.app import create_app
from rodnik.config import Settings
from rodnik.core.db import Base
from rodnik.core.models import (
    Account,
    Channel,
    Delivery,
    EventKind,
    Identity,
    Registration,
    Submitter,
)
from rodnik.core.services import events

TOKEN = "123:test"


def sign(user: dict, token: str = TOKEN) -> str:
    data = {"auth_date": "1700000000", "user": json.dumps(user)}
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    data["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(data)


def form(shift_ids: list[int], **extra) -> dict:
    return {
        "submittedBy": Submitter.GUARDIAN,
        "participantName": "Петя Иванов",
        "age": 10,
        "city": "Тюмень",
        "firstTime": True,
        "guardianName": "Анна Иванова",
        "guardianPhone": "+7 900 123-45-67",
        "consent": True,
        "shiftIds": shift_ids,
        **extra,
    }


@pytest.fixture
async def maker():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def client(maker):
    app = create_app(maker, Settings(BOT_TOKEN=TOKEN, ADMIN_IDS=[1], MAX_ADMIN_IDS=[]))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
async def shifts(maker):
    async with maker() as s:
        small = await events.create(s, "Первая смена", max_participants=1)
        free = await events.create(s, "Вторая смена")
        closed = await events.create(s, "Закрытая")
        closed.is_active = False
        await s.commit()
        return small.id, free.id, closed.id


async def count(maker, model, *where) -> int:
    async with maker() as s:
        return await s.scalar(select(func.count()).select_from(model).where(*where))


async def deliveries(maker) -> list[tuple[str, str]]:
    async with maker() as s:
        rows = await s.scalars(select(Delivery).order_by(Delivery.id))
        return [(d.channel, d.external_id) for d in rows]


async def test_shifts_list(client, shifts):
    small, free, _ = shifts

    res = await client.get("/api/shifts")

    assert res.status_code == 200
    assert [(s["id"], s["slotsLeft"]) for s in res.json()] == [(small, 1), (free, None)]


async def test_register_with_signature(client, maker, shifts):
    small, free, _ = shifts
    init = sign({"id": 555, "first_name": "Анна", "username": "anna"})

    res = await client.post("/api/register", json=form([free], telegramInitData=init))

    assert res.json()["success"] is True
    assert res.json()["created"] == 1
    async with maker() as s:
        identity = await s.scalar(select(Identity).where(Identity.external_id == "555"))
        assert identity.channel == Channel.TELEGRAM
        regs = list(await s.scalars(select(Registration).order_by(Registration.id)))
    assert [r.account_id for r in regs] == [identity.account_id]
    assert regs[0].guardian_phone == "+79001234567"
    assert regs[0].consent_at is not None
    assert regs[0].city == "Тюмень"
    # уведомление админу и подтверждение заявителю
    assert await deliveries(maker) == [(Channel.TELEGRAM, "1"), (Channel.TELEGRAM, "555")]


async def test_register_without_signature(client, maker, shifts):
    _, free, _ = shifts

    res = await client.post("/api/register", json=form([free]))

    assert res.json()["success"] is True
    assert await count(maker, Identity) == 0
    async with maker() as s:
        account = await s.scalar(select(Account))
    assert account.full_name == "Анна Иванова"
    assert account.phone == "+79001234567"
    # подтверждать некуда, только админу
    assert await deliveries(maker) == [(Channel.TELEGRAM, "1")]


async def test_bad_signature_is_anonymous(client, maker, shifts):
    _, free, _ = shifts
    init = sign({"id": 555}, token="999:other")

    res = await client.post("/api/register", json=form([free], telegramInitData=init))

    assert res.json()["success"] is True
    assert await count(maker, Identity) == 0


async def test_errors(client, maker, shifts):
    small, _, closed = shifts
    await client.post("/api/register", json=form([small], participantName="Оля Петрова"))

    errors = {}
    for shift_id in (small, closed, 999):
        body = (await client.post("/api/register", json=form([shift_id]))).json()
        assert body["success"] is False
        errors[shift_id] = body["results"][0]["error"]

    assert errors == {small: "no_slots", closed: "event_inactive", 999: "event_not_found"}


async def test_one_event_per_application(client, shifts):
    small, free, _ = shifts

    res = await client.post("/api/register", json=form([small, free]))

    assert res.status_code == 422


async def test_repeat_registration(client, maker, shifts):
    _, free, _ = shifts
    init = sign({"id": 555})
    await client.post("/api/register", json=form([free], telegramInitData=init))

    res = await client.post("/api/register", json=form([free], telegramInitData=init))

    assert res.json()["success"] is False
    assert res.json()["results"][0]["error"] == "already_registered"
    assert await count(maker, Registration) == 1


async def test_no_consent(client, maker, shifts):
    _, free, _ = shifts

    res = await client.post("/api/register", json=form([free], consent=False))

    assert res.json()["success"] is False
    assert res.json()["results"][0]["error"] == "no_consent"
    # неудачная заявка не оставляет пустой аккаунт
    assert await count(maker, Account) == 0
    assert await deliveries(maker) == []


async def test_bad_phone(client, shifts):
    _, free, _ = shifts

    res = await client.post("/api/register", json=form([free], guardianPhone="123"))

    assert res.json()["results"][0]["error"] == "bad_phone"


async def test_teen_registers_self(client, maker, shifts):
    _, free, _ = shifts

    res = await client.post("/api/register", json=form([free], submittedBy=Submitter.PARTICIPANT))

    assert res.json()["success"] is True
    async with maker() as s:
        reg = await s.scalar(select(Registration))
        account = await s.get(Account, reg.account_id)
    assert reg.submitted_by == Submitter.PARTICIPANT
    # заявитель не родитель, его данные не подставляем из взрослого
    assert account.phone is None


async def test_list_has_kind_and_price(client, maker, shifts):
    async with maker() as s:
        await events.create(s, "Мастер-класс", price=500, kind=EventKind.EVENT)
        await s.commit()

    items = (await client.get("/api/shifts")).json()

    assert [(i["kind"], i["price"]) for i in items][-1] == ("event", 500)
    assert items[0]["kind"] == "shift"


async def test_register_for_event_uses_participant_as_contact(client, maker):
    async with maker() as s:
        workshop = await events.create(s, "Мастер-класс", kind=EventKind.EVENT)
        await s.commit()
    payload = {
        "participantName": "Анна Иванова",
        "guardianPhone": "8 911 000-00-00",
        "submittedBy": "guardian",
        "age": 40,
        "consent": True,
        "shiftIds": [workshop.id],
    }

    res = await client.post("/api/register", json=payload)

    assert res.json()["success"] is True
    async with maker() as s:
        reg = await s.scalar(select(Registration))
    assert (reg.guardian_name, reg.guardian_phone) == ("Анна Иванова", "+79110000000")
    assert reg.submitted_by == Submitter.PARTICIPANT
    assert reg.age_at_start is None


async def test_prefill_from_previous_registration(client, shifts):
    _, free, _ = shifts
    init = sign({"id": 555, "first_name": "Анна"})
    assert (await client.post("/api/prefill", json={"telegramInitData": init})).json() == {
        "guardianName": None,
        "guardianPhone": None,
        "contactName": None,
        "contactPhone": None,
        "participants": [],
    }
    await client.post("/api/register", json=form([free], telegramInitData=init))

    data = (await client.post("/api/prefill", json={"telegramInitData": init})).json()

    assert data == {
        "guardianName": "Анна Иванова",
        "guardianPhone": "+79001234567",
        "contactName": "Анна Иванова",
        "contactPhone": "+79001234567",
        "participants": ["Петя Иванов"],
    }
    bad = sign({"id": 555}, token="999:other")
    assert (await client.post("/api/prefill", json={"telegramInitData": bad})).json()[
        "participants"
    ] == []


async def test_age_out_of_range_via_api(client, maker):
    async with maker() as s:
        kids = await events.create(s, "Детская смена", age_min=8, age_max=16)
        await s.commit()

    listed = (await client.get("/api/shifts")).json()[0]
    res = await client.post("/api/register", json=form([kids.id], age=40))

    assert (listed["ageMin"], listed["ageMax"]) == (8, 16)
    assert res.json()["success"] is False
    assert res.json()["results"][0]["error"] == "age_out_of_range"


async def test_events_get_distinct_preset_images(client, maker, shifts):
    async with maker() as s:
        own = await events.create(s, "Своя картинка")
        own.image = "/media/own.webp"
        await s.commit()

    images = [i["image"] for i in (await client.get("/api/shifts")).json()]

    assert "/media/own.webp" in images
    presets = [i for i in images if i != "/media/own.webp"]
    assert len(set(presets)) == len(presets)
    assert all(i.startswith("/webapp/img/presets/") for i in presets)


async def test_register_with_companions(client, maker):
    async with maker() as s:
        family = await events.create(s, "3 смена", max_participants=3, with_parents=True)
        await s.commit()

    listed = (await client.get("/api/shifts")).json()[0]
    res = await client.post(
        "/api/register", json=form([family.id], companions=["Анна Иванова", "Иван Иванов"])
    )

    assert listed["withParents"] is True
    assert res.json()["success"] is True
    async with maker() as s:
        reg = await s.scalar(select(Registration))
    assert reg.companions == ["Анна Иванова", "Иван Иванов"]
    assert (await client.get("/api/shifts")).json()[0]["slotsLeft"] == 0


async def test_too_many_companions_rejected(client, shifts):
    _, free, _ = shifts

    res = await client.post("/api/register", json=form([free], companions=["А", "Б", "В"]))

    assert res.status_code == 422
