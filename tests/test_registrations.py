import pytest
from helpers import FORM
from sqlalchemy import select

from rodnik.core import texts
from rodnik.core.models import Channel, Delivery, EventKind, RegistrationStatus, Submitter
from rodnik.core.services import accounts, children, events, linking, registrations
from rodnik.core.services.registrations import Guardian, RegisterError, RegistrationError

ADMINS = {(Channel.TELEGRAM, "1")}


async def deliveries(session) -> list[tuple[str, str]]:
    rows = await session.scalars(select(Delivery).order_by(Delivery.id))
    return [(d.channel, d.external_id) for d in rows]


async def test_register_child_notifies_admins(session, account, event):
    child = await children.add(session, account.id, "Петя", "Иванов")

    reg = await registrations.register(
        session, account.id, event.id, child_id=child.id, admins=ADMINS, **FORM
    )

    assert reg.status == RegistrationStatus.PENDING
    assert await deliveries(session) == [(Channel.TELEGRAM, "1")]


async def test_cannot_register_same_child_twice(session, account, event):
    child = await children.add(session, account.id, "Петя", "Иванов")
    await registrations.register(session, account.id, event.id, child_id=child.id, **FORM)

    with pytest.raises(RegistrationError) as err:
        await registrations.register(session, account.id, event.id, child_id=child.id, **FORM)
    assert err.value.reason == RegisterError.ALREADY_REGISTERED


async def test_can_register_several_other_participants(session, account, event):
    await registrations.register(session, account.id, event.id, participant_name="Оля", **FORM)
    await registrations.register(session, account.id, event.id, participant_name="Маша", **FORM)

    with pytest.raises(RegistrationError) as err:
        await registrations.register(
            session, account.id, event.id, participant_name=" оля ", **FORM
        )
    assert err.value.reason == RegisterError.ALREADY_REGISTERED


async def test_no_slots(session, account, event):
    await registrations.register(session, account.id, event.id, participant_name="Оля", **FORM)
    await registrations.register(session, account.id, event.id, participant_name="Маша", **FORM)

    with pytest.raises(RegistrationError) as err:
        await registrations.register(session, account.id, event.id, participant_name="Даша", **FORM)
    assert err.value.reason == RegisterError.NO_SLOTS


async def test_cancelled_registration_frees_slot(session, account, event):
    first = await registrations.register(
        session, account.id, event.id, participant_name="Оля", **FORM
    )
    await registrations.register(session, account.id, event.id, participant_name="Маша", **FORM)
    await registrations.cancel_own(session, account.id, first.id)

    await registrations.register(session, account.id, event.id, participant_name="Даша", **FORM)


async def test_inactive_event(session, account, event):
    await events.set_active(session, event.id, False)

    with pytest.raises(RegistrationError) as err:
        await registrations.register(session, account.id, event.id, participant_name="Оля", **FORM)
    assert err.value.reason == RegisterError.EVENT_INACTIVE


async def test_cannot_register_foreign_child(session, account, event):
    other, _ = await accounts.get_or_create(session, Channel.TELEGRAM, "200")
    foreign = await children.add(session, other.id, "Чужой", "Ребенок")

    with pytest.raises(RegistrationError) as err:
        await registrations.register(session, account.id, event.id, child_id=foreign.id, **FORM)
    assert err.value.reason == RegisterError.CHILD_NOT_FOUND


async def test_cannot_cancel_foreign_registration(session, account, event):
    other, _ = await accounts.get_or_create(session, Channel.TELEGRAM, "200")
    reg = await registrations.register(session, other.id, event.id, participant_name="Оля", **FORM)

    assert not await registrations.cancel_own(session, account.id, reg.id)


async def test_cannot_delete_foreign_child(session, account):
    other, _ = await accounts.get_or_create(session, Channel.TELEGRAM, "200")
    foreign = await children.add(session, other.id, "Чужой", "Ребенок")

    assert not await children.delete_owned(session, account.id, foreign.id)


async def test_delete_child_removes_its_registrations(session, account, event):
    child = await children.add(session, account.id, "Петя", "Иванов")
    await registrations.register(session, account.id, event.id, child_id=child.id, **FORM)

    assert await children.delete_owned(session, account.id, child.id)
    assert await registrations.list_for_account(session, account.id) == []


async def test_status_change_notifies_all_account_messengers(session, account, event):
    code = await linking.create_code(session, account.id)
    await linking.redeem_code(session, code, Channel.MAX, "900")
    reg = await registrations.register(
        session, account.id, event.id, participant_name="Оля", **FORM
    )

    await registrations.set_status(session, reg.id, RegistrationStatus.CONFIRMED)

    assert set(await deliveries(session)) == {(Channel.TELEGRAM, "100"), (Channel.MAX, "900")}


async def test_stats(session, account, event):
    reg = await registrations.register(
        session, account.id, event.id, participant_name="Оля", **FORM
    )
    await registrations.register(session, account.id, event.id, participant_name="Маша", **FORM)
    await registrations.set_status(session, reg.id, RegistrationStatus.CONFIRMED)

    assert await registrations.stats(session) == {"total": 2, "confirmed": 1, "pending": 1}


async def test_delete_event_with_registrations(session, account, event):
    await registrations.register(session, account.id, event.id, participant_name="Оля", **FORM)

    assert await events.delete(session, event.id)
    assert await registrations.list_for_account(session, account.id) == []


async def test_delete_registration_frees_slot(session, account, event):
    first = await registrations.register(
        session, account.id, event.id, participant_name="Оля", **FORM
    )
    await registrations.register(session, account.id, event.id, participant_name="Маша", **FORM)

    assert await registrations.delete(session, first.id)
    assert not await registrations.delete(session, first.id)
    await registrations.register(session, account.id, event.id, participant_name="Даша", **FORM)


async def test_offline_account_can_register_without_messenger(session, event):
    account = await accounts.create_offline(session, first_name=" Ирина ", phone="+79001112233")
    reg = await registrations.register(
        session, account.id, event.id, participant_name="Оля", **FORM
    )

    assert account.first_name == "Ирина"
    assert await registrations.set_status(session, reg.id, RegistrationStatus.CONFIRMED)
    assert await deliveries(session) == []


async def test_list_all_skips_cancelled_and_keeps_order(session, account, event):
    other = await events.create(session, "Осенняя смена")
    first = await registrations.register(
        session, account.id, event.id, participant_name="Оля", **FORM
    )
    cancelled = await registrations.register(
        session, account.id, other.id, participant_name="Маша", **FORM
    )
    last = await registrations.register(
        session, account.id, other.id, participant_name="Даша", **FORM
    )
    await registrations.cancel_own(session, account.id, cancelled.id)

    regs = await registrations.list_all(session)

    assert [r.id for r in regs] == [first.id, last.id]
    assert regs[1].event.title == "Осенняя смена"


async def test_last_contact_and_past_participants(session, account, event):
    assert await registrations.last_contact(session, account.id) is None
    workshop = await events.create(session, "Мастер-класс", kind=EventKind.EVENT)
    await registrations.register(session, account.id, event.id, participant_name="Петя", **FORM)
    await registrations.register(session, account.id, event.id, participant_name="Оля", **FORM)
    await registrations.register(
        session,
        account.id,
        workshop.id,
        participant_name="Анна Иванова",
        guardian=Guardian("Анна Иванова", "8 911 000-00-00"),
        submitted_by=Submitter.PARTICIPANT,
        consent=True,
    )

    assert await registrations.last_contact(session, account.id) == Guardian(
        "Анна Иванова", "+79110000000"
    )
    # только дети со смен, новые первыми
    assert await registrations.past_participants(session, account.id) == ["Оля", "Петя"]


async def test_event_notice_has_no_parent_warning(session, account):
    workshop = await events.create(session, "Мастер-класс", kind=EventKind.EVENT)
    reg = await registrations.register(
        session,
        account.id,
        workshop.id,
        participant_name="Анна Иванова",
        guardian=Guardian("Анна Иванова", "+79110000000"),
        submitted_by=Submitter.PARTICIPANT,
        consent=True,
    )

    text = texts.new_registration(workshop, "Анна Иванова", reg)
    assert "Мероприятие: Мастер-класс" in text
    assert "не родитель" not in text


async def test_last_contact_by_kind(session, account, event):
    workshop = await events.create(session, "Мастер-класс", kind=EventKind.EVENT)
    await registrations.register(session, account.id, event.id, participant_name="Петя", **FORM)
    await registrations.register(
        session,
        account.id,
        workshop.id,
        participant_name="Петя Иванов",
        guardian=Guardian("Петя Иванов", "+79110000000"),
        submitted_by=Submitter.PARTICIPANT,
        consent=True,
    )

    shift_contact = await registrations.last_contact(session, account.id, EventKind.SHIFT)
    event_contact = await registrations.last_contact(session, account.id, EventKind.EVENT)
    assert shift_contact.name == "Анна Иванова"
    assert event_contact.name == "Петя Иванов"


async def test_event_contact_falls_back_to_parent(session, account, event):
    await registrations.register(session, account.id, event.id, participant_name="Петя", **FORM)

    contact = await registrations.last_contact(session, account.id, EventKind.EVENT)

    assert contact.name == "Анна Иванова"


async def test_age_out_of_range_is_rejected(session, account):
    kids = await events.create(session, "Детская смена", age_min=8, age_max=16)

    with pytest.raises(RegistrationError) as err:
        await registrations.register(
            session, account.id, kids.id, participant_name="Петя", age_at_start=40, **FORM
        )
    assert err.value.reason == RegisterError.AGE_OUT_OF_RANGE
    reg = await registrations.register(
        session, account.id, kids.id, participant_name="Петя", age_at_start=16, **FORM
    )
    assert reg.age_at_start == 16


async def test_companions_take_seats(session, account):
    family = await events.create(session, "3 смена", max_participants=4, with_parents=True)

    reg = await registrations.register(
        session,
        account.id,
        family.id,
        participant_name="Петя",
        companions=["Анна Иванова", "  ", "Иван Иванов"],
        admins=ADMINS,
        **FORM,
    )

    assert reg.companions == ["Анна Иванова", "Иван Иванов"]
    assert await events.slots_left(session, family) == 1
    notice = (await session.scalars(select(Delivery))).all()[-1].text
    assert "Едут с ребенком: Анна Иванова, Иван Иванов" in notice
    # на одно оставшееся место заявку с родителем не принять
    with pytest.raises(RegistrationError) as err:
        await registrations.register(
            session, account.id, family.id, participant_name="Оля", companions=["Анна"], **FORM
        )
    assert err.value.reason == RegisterError.NO_SLOTS
    await registrations.register(session, account.id, family.id, participant_name="Оля", **FORM)
    assert await events.slots_left(session, family) == 0


async def test_companions_ignored_without_flag(session, account, event):
    reg = await registrations.register(
        session, account.id, event.id, participant_name="Петя", companions=["Анна"], **FORM
    )

    assert reg.companions == []
    assert reg.seats == 1


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  анна-мария   иванова ", "Анна-Мария Иванова"),
        ("ИВАНОВА АННА СЕРГЕЕВНА", "Иванова Анна Сергеевна"),
        ("МакДональд Джон", "МакДональд Джон"),
        ("д'артаньян шарль", "Д'артаньян Шарль"),
        ("Анна2 Иванова", None),
        ("Анна <Иванова>", None),
        ("🙂", None),
        ("а", None),
    ],
)
def test_normalize_name(raw, expected):
    assert registrations.normalize_name(raw) == expected


async def test_register_capitalizes_and_rejects_bad_names(session, account, event):
    reg = await registrations.register(
        session, account.id, event.id, participant_name="петя иванов", **FORM
    )
    assert reg.participant_name == "Петя Иванов"

    with pytest.raises(RegistrationError) as err:
        await registrations.register(
            session, account.id, event.id, participant_name="Петя 123", **FORM
        )
    assert err.value.reason == RegisterError.BAD_NAME
