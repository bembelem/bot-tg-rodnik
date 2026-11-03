import pytest
from sqlalchemy import select

from rodnik.core.models import Channel, Delivery, RegistrationStatus
from rodnik.core.services import children, events, linking, parents, registrations
from rodnik.core.services.registrations import RegisterError, RegistrationError

ADMINS = {(Channel.TELEGRAM, "1")}


async def deliveries(session) -> list[tuple[str, str]]:
    rows = await session.scalars(select(Delivery).order_by(Delivery.id))
    return [(d.channel, d.external_id) for d in rows]


async def test_register_child_notifies_admins(session, parent, event):
    child = await children.add(session, parent.id, "Петя", "Иванов")

    reg = await registrations.register(
        session, parent.id, event.id, child_id=child.id, admins=ADMINS
    )

    assert reg.status == RegistrationStatus.PENDING
    assert await deliveries(session) == [(Channel.TELEGRAM, "1")]


async def test_cannot_register_same_child_twice(session, parent, event):
    child = await children.add(session, parent.id, "Петя", "Иванов")
    await registrations.register(session, parent.id, event.id, child_id=child.id)

    with pytest.raises(RegistrationError) as err:
        await registrations.register(session, parent.id, event.id, child_id=child.id)
    assert err.value.reason == RegisterError.ALREADY_REGISTERED


async def test_can_register_several_other_participants(session, parent, event):
    await registrations.register(session, parent.id, event.id, participant_name="Оля")
    await registrations.register(session, parent.id, event.id, participant_name="Маша")

    with pytest.raises(RegistrationError):
        await registrations.register(session, parent.id, event.id, participant_name=" оля ")


async def test_no_slots(session, parent, event):
    await registrations.register(session, parent.id, event.id, participant_name="Оля")
    await registrations.register(session, parent.id, event.id, participant_name="Маша")

    with pytest.raises(RegistrationError) as err:
        await registrations.register(session, parent.id, event.id, participant_name="Даша")
    assert err.value.reason == RegisterError.NO_SLOTS


async def test_cancelled_registration_frees_slot(session, parent, event):
    first = await registrations.register(session, parent.id, event.id, participant_name="Оля")
    await registrations.register(session, parent.id, event.id, participant_name="Маша")
    await registrations.cancel_own(session, parent.id, first.id)

    await registrations.register(session, parent.id, event.id, participant_name="Даша")


async def test_inactive_event(session, parent, event):
    await events.set_active(session, event.id, False)

    with pytest.raises(RegistrationError) as err:
        await registrations.register(session, parent.id, event.id, participant_name="Оля")
    assert err.value.reason == RegisterError.EVENT_INACTIVE


async def test_cannot_register_foreign_child(session, parent, event):
    other, _ = await parents.get_or_create(session, Channel.TELEGRAM, "200")
    foreign = await children.add(session, other.id, "Чужой", "Ребенок")

    with pytest.raises(RegistrationError) as err:
        await registrations.register(session, parent.id, event.id, child_id=foreign.id)
    assert err.value.reason == RegisterError.CHILD_NOT_FOUND


async def test_cannot_cancel_foreign_registration(session, parent, event):
    other, _ = await parents.get_or_create(session, Channel.TELEGRAM, "200")
    reg = await registrations.register(session, other.id, event.id, participant_name="Оля")

    assert not await registrations.cancel_own(session, parent.id, reg.id)


async def test_cannot_delete_foreign_child(session, parent):
    other, _ = await parents.get_or_create(session, Channel.TELEGRAM, "200")
    foreign = await children.add(session, other.id, "Чужой", "Ребенок")

    assert not await children.delete_owned(session, parent.id, foreign.id)


async def test_delete_child_removes_its_registrations(session, parent, event):
    child = await children.add(session, parent.id, "Петя", "Иванов")
    await registrations.register(session, parent.id, event.id, child_id=child.id)

    assert await children.delete_owned(session, parent.id, child.id)
    assert await registrations.list_for_parent(session, parent.id) == []


async def test_status_change_notifies_all_parent_messengers(session, parent, event):
    code = await linking.create_code(session, parent.id)
    await linking.redeem_code(session, code, Channel.MAX, "900")
    reg = await registrations.register(session, parent.id, event.id, participant_name="Оля")

    await registrations.set_status(session, reg.id, RegistrationStatus.CONFIRMED)

    assert set(await deliveries(session)) == {(Channel.TELEGRAM, "100"), (Channel.MAX, "900")}


async def test_stats(session, parent, event):
    reg = await registrations.register(session, parent.id, event.id, participant_name="Оля")
    await registrations.register(session, parent.id, event.id, participant_name="Маша")
    await registrations.set_status(session, reg.id, RegistrationStatus.CONFIRMED)

    assert await registrations.stats(session) == {"total": 2, "confirmed": 1, "pending": 1}


async def test_delete_event_with_registrations(session, parent, event):
    await registrations.register(session, parent.id, event.id, participant_name="Оля")

    assert await events.delete(session, event.id)
    assert await registrations.list_for_parent(session, parent.id) == []
