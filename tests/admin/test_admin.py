"""Админка без браузера: HTTP-запросы к SQLAdmin поверх базы в памяти."""

from admin_helpers import make_settings
from fastapi import FastAPI
from helpers import FORM
from sqlalchemy import func, select

from rodnik import media
from rodnik.admin import mount
from rodnik.core.models import Account, Channel, Delivery, Registration, RegistrationStatus
from rodnik.core.services import accounts, children, events, registrations

NEW_REG = {
    "event_id": "1",
    "account_id": "0",
    "child_id": "0",
    "participant_name": "Оля Петрова",
    "age_at_start": "12",
    "city": "Пермь",
    "first_time": "1",
    "guardian_name": "Ирина Петрова",
    "guardian_phone": "8 (900) 111-22-33",
    "submitted_by": "guardian",
    "consent": "y",
    "comment": "",
    "save": "Save",
}


async def setup_two_registrations(db, max_participants=None):
    account, _ = await accounts.get_or_create(db, Channel.TELEGRAM, "100", first_name="Анна")
    event = await events.create(db, "Летняя смена", max_participants=max_participants)
    child = await children.add(db, account.id, "Петя", "Иванов")
    first = await registrations.register(db, account.id, event.id, child_id=child.id, **FORM)
    second = await registrations.register(db, account.id, event.id, participant_name="Маша", **FORM)
    await db.commit()
    return event, first, second


async def count(session_maker, model) -> int:
    async with session_maker() as s:
        return await s.scalar(select(func.count()).select_from(model))


async def statuses(session_maker) -> list[str]:
    async with session_maker() as s:
        return list(await s.scalars(select(Registration.status).order_by(Registration.id)))


async def test_admin_requires_login(anonymous, db, session_maker):
    await setup_two_registrations(db)

    for url in ("/admin/", "/admin/registration/list", "/admin/registration/details/1"):
        response = await anonymous.get(url)
        assert response.status_code == 302
        assert response.headers["location"].endswith("/admin/login")

    response = await anonymous.get("/admin/registration/action/confirm?pks=1")
    assert response.status_code == 302
    assert await statuses(session_maker) == [RegistrationStatus.PENDING] * 2


async def test_wrong_password(anonymous):
    response = await anonymous.post("/admin/login", data={"username": "admin", "password": "x"})

    assert response.status_code == 400
    assert (await anonymous.get("/admin/")).status_code == 302


async def test_not_mounted_without_credentials(session_maker):
    app = FastAPI()

    assert mount(app, session_maker, make_settings(ADMIN_PANEL_PASSWORD="")) is None
    assert not any(getattr(r, "path", "") == "/admin" for r in app.routes)


async def test_status_action_for_several_registrations_queues_notifications(
    admin, db, session_maker
):
    await setup_two_registrations(db)

    response = await admin.get("/admin/registration/action/confirm?pks=1,2")

    assert response.status_code == 302
    assert await statuses(session_maker) == [RegistrationStatus.CONFIRMED] * 2
    async with session_maker() as s:
        queued = list(await s.scalars(select(Delivery)))
    assert [(d.channel, d.external_id) for d in queued] == [(Channel.TELEGRAM, "100")] * 2
    assert all("подтверждена" in d.text for d in queued)


async def test_waitlist_and_cancel_actions(admin, db, session_maker):
    await setup_two_registrations(db)

    await admin.get("/admin/registration/action/waitlist?pks=1")
    await admin.get("/admin/registration/action/cancel?pks=2")

    assert await statuses(session_maker) == [
        RegistrationStatus.WAITLIST,
        RegistrationStatus.CANCELLED,
    ]
    assert await count(session_maker, Delivery) == 2


async def test_manual_add_respects_slot_limit(admin, db, session_maker):
    await setup_two_registrations(db, max_participants=2)

    response = await admin.post("/admin/registration/create", data=NEW_REG)

    assert response.status_code == 400
    assert "нет свободных мест" in response.text
    assert await count(session_maker, Registration) == 2
    # заявитель для новой записи не остался висеть
    assert await count(session_maker, Account) == 1


async def test_manual_add_rejects_duplicate(admin, db, session_maker):
    await setup_two_registrations(db)

    response = await admin.post(
        "/admin/registration/create",
        data=NEW_REG | {"account_id": "1", "participant_name": "маша"},
    )

    assert response.status_code == 400
    assert "уже записан" in response.text


async def test_manual_add_without_consent_is_refused(admin, db, session_maker):
    await setup_two_registrations(db)
    data = {k: v for k, v in NEW_REG.items() if k != "consent"}

    response = await admin.post("/admin/registration/create", data=data)

    assert response.status_code == 400
    assert "согласия" in response.text


async def test_manual_add_creates_offline_applicant_and_notifies_admins(admin, db, session_maker):
    await setup_two_registrations(db)

    response = await admin.post("/admin/registration/create", data=NEW_REG)

    assert response.status_code == 302
    async with session_maker() as s:
        reg = await s.scalar(select(Registration).order_by(Registration.id.desc()))
        applicant = await s.get(Account, reg.account_id)
        queued = list(await s.scalars(select(Delivery)))
    assert reg.participant_name == "Оля Петрова"
    assert reg.guardian_phone == "+79001112233"
    assert reg.first_time is True and reg.consent_at is not None
    assert applicant.first_name == "Ирина Петрова"
    assert [(d.channel, d.external_id) for d in queued] == [(Channel.TELEGRAM, "1")]


async def test_edit_normalizes_phone_and_keeps_status(admin, db, session_maker):
    await setup_two_registrations(db)
    data = {
        "participant_name": "Маша Сидорова",
        "age_at_start": "11",
        "city": "Пермь",
        "first_time": "0",
        "guardian_name": "Анна Иванова",
        "guardian_phone": "8 900 555 44 33",
        "paid": "y",
        "comment": "",
        "admin_comment": "звонили",
        "status": "confirmed",
        "save": "Save",
    }

    response = await admin.post("/admin/registration/edit/2", data=data)

    assert response.status_code == 302
    async with session_maker() as s:
        reg = await s.get(Registration, 2)
    assert reg.guardian_phone == "+79005554433"
    assert reg.paid and reg.first_time is False and reg.admin_comment == "звонили"
    assert reg.status == RegistrationStatus.PENDING

    response = await admin.post("/admin/registration/edit/2", data=data | {"guardian_phone": "123"})
    assert response.status_code == 400


async def test_delete_registration(admin, db, session_maker):
    await setup_two_registrations(db)

    response = await admin.delete("/admin/registration/delete?pks=1")

    assert response.status_code == 200
    assert await count(session_maker, Registration) == 1


async def test_delete_event_with_registrations(admin, db, session_maker):
    await setup_two_registrations(db)

    response = await admin.delete("/admin/event/delete?pks=1")

    assert response.status_code == 200
    assert await count(session_maker, Registration) == 0


async def test_close_and_open_event(admin, db, session_maker):
    event, *_ = await setup_two_registrations(db)

    await admin.get(f"/admin/event/action/disable?pks={event.id}")
    async with session_maker() as s:
        assert not (await events.get(s, event.id)).is_active

    await admin.get(f"/admin/event/action/enable?pks={event.id}")
    async with session_maker() as s:
        assert (await events.get(s, event.id)).is_active


async def test_export_event_participants_csv(admin, db, session_maker):
    event, _, second = await setup_two_registrations(db)
    async with session_maker() as s:
        await registrations.set_status(s, second.id, RegistrationStatus.CANCELLED)
        await s.commit()

    response = await admin.get(f"/admin/event/action/export-csv?pks={event.id}")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    lines = response.content.decode("utf-8-sig").splitlines()
    assert lines[0].startswith("Событие;Участник;")
    # отмененные в списки на смену не попадают
    assert len(lines) == 2
    assert "Петя Иванов" in lines[1] and "+79001234567" in lines[1]


async def test_pages_render(admin, db):
    await setup_two_registrations(db)

    for url in (
        "/admin/registration/list",
        "/admin/registration/list?search=Петя",
        "/admin/registration/list?search=8900123",
        "/admin/registration/list?event_id=1&status=pending&paid=false&not_guardian=yes",
        "/admin/registration/details/1",
        "/admin/registration/create",
        "/admin/registration/edit/1",
        "/admin/event/list",
        "/admin/event/details/1",
        "/admin/event/create",
        "/admin/account/list",
        "/admin/account/details/1",
        "/admin/delivery/list?undelivered=yes",
    ):
        response = await admin.get(url)
        assert response.status_code == 200, url

    found = await admin.get("/admin/registration/list?search=8900123")
    assert "Петя Иванов" in found.text


async def test_create_event_with_kind(admin, session_maker):
    data = {
        "kind": "event",
        "title": "Мастер-класс",
        "description": "",
        "start_date": "",
        "end_date": "",
        "price": "0",
        "max_participants": "",
        "age_min": "",
        "age_max": "",
        "is_active": "y",
        "save": "Save",
    }
    response = await admin.post("/admin/event/create", data=data)

    assert response.status_code in (302, 303)
    async with session_maker() as s:
        event = await events.get(s, 1)
    assert event.kind == "event"
    listing = await admin.get("/admin/event/list")
    assert "Мероприятие" in listing.text


EVENT_FORM = {
    "kind": "shift",
    "title": "Смена с картинкой",
    "description": "",
    "start_date": "",
    "end_date": "",
    "price": "0",
    "max_participants": "",
    "age_min": "",
    "age_max": "",
    "is_active": "y",
    "save": "Save",
}


async def test_event_image_from_presets(admin, session_maker):
    preset = media.preset_urls()[2]

    page = await admin.get("/admin/event/create")
    response = await admin.post("/admin/event/create", data=EVENT_FORM | {"image": preset})

    assert "Картинка 3" in page.text
    assert response.status_code in (302, 303)
    async with session_maker() as s:
        assert (await events.get(s, 1)).image == preset


async def test_event_image_upload(session_maker, tmp_path):
    from admin_helpers import LOGIN
    from conftest import client_for

    app = FastAPI()
    mount(app, session_maker, make_settings(DB_URL=f"sqlite+aiosqlite:///{tmp_path}/db.sqlite3"))
    async with client_for(app) as client:
        await client.post("/admin/login", data=LOGIN)
        response = await client.post(
            "/admin/event/create",
            data=EVENT_FORM | {"image": ""},
            files={"image_file": ("winter.png", b"\x89PNG fake", "image/png")},
        )

    assert response.status_code in (302, 303)
    async with session_maker() as s:
        image = (await events.get(s, 1)).image
    assert image.startswith("/media/") and image.endswith(".png")
    assert (tmp_path / "uploads" / image.removeprefix("/media/")).read_bytes() == b"\x89PNG fake"


async def test_event_without_image_is_auto(admin, session_maker):
    await admin.post("/admin/event/create", data=EVENT_FORM | {"image": ""})

    async with session_maker() as s:
        assert (await events.get(s, 1)).image is None


async def test_event_with_parents_flag(admin, session_maker):
    await admin.post("/admin/event/create", data=EVENT_FORM | {"with_parents": "y"})

    async with session_maker() as s:
        assert (await events.get(s, 1)).with_parents is True


async def test_no_children_section(admin):
    page = await admin.get("/admin/")

    assert "/admin/child/list" not in page.text
    assert (await admin.get("/admin/child/list")).status_code == 404


async def test_interface_is_russian(admin):
    index = await admin.get("/admin/")
    listing = await admin.get("/admin/registration/list")
    create = await admin.get("/admin/event/create")

    assert "/admin/registration/list" in index.text
    for word in ("Выйти", "Показывать по", "Действия с выбранными", "Фильтры"):
        assert word in listing.text
    assert "Записей пока нет" in listing.text
    assert 'value="Save"' in create.text and ">Сохранить</button>" in create.text
    for english in ("Logout", "/ Page", "Showing", "Apply Filter"):
        assert english not in listing.text
