from sqlalchemy import select

from rodnik.core.delivery import MAX_ATTEMPTS, deliver_pending
from rodnik.core.models import Channel, Delivery
from rodnik.core.services import linking, notifications, parents


class FakeMessenger:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.sent: list[tuple[str, str]] = []

    async def send_text(self, external_id: str, text: str) -> None:
        if self.fail:
            raise RuntimeError("сеть недоступна")
        self.sent.append((external_id, text))


async def linked_parent(session):
    parent, _ = await parents.get_or_create(session, Channel.TELEGRAM, "100")
    code = await linking.create_code(session, parent.id)
    await linking.redeem_code(session, code, Channel.MAX, "900")
    return parent


async def test_message_reaches_both_messengers(session):
    parent = await linked_parent(session)
    tg, mx = FakeMessenger(), FakeMessenger()
    await notifications.to_parent(session, parent.id, "привет")

    sent = await deliver_pending(session, {Channel.TELEGRAM: tg, Channel.MAX: mx})

    assert sent == 2
    assert tg.sent == [("100", "привет")]
    assert mx.sent == [("900", "привет")]
    assert await deliver_pending(session, {Channel.TELEGRAM: tg, Channel.MAX: mx}) == 0


async def test_failed_channel_does_not_duplicate_other(session):
    parent = await linked_parent(session)
    tg, mx = FakeMessenger(), FakeMessenger(fail=True)
    await notifications.to_parent(session, parent.id, "привет")

    await deliver_pending(session, {Channel.TELEGRAM: tg, Channel.MAX: mx})
    mx.fail = False
    await deliver_pending(session, {Channel.TELEGRAM: tg, Channel.MAX: mx})

    assert tg.sent == [("100", "привет")]
    assert mx.sent == [("900", "привет")]


async def test_gives_up_after_max_attempts(session):
    parent = await linked_parent(session)
    mx = FakeMessenger(fail=True)
    await notifications.to_parent(session, parent.id, "привет")

    for _ in range(MAX_ATTEMPTS + 2):
        await deliver_pending(session, {Channel.MAX: mx})

    item = await session.scalar(select(Delivery).where(Delivery.channel == Channel.MAX))
    assert item.attempts == MAX_ATTEMPTS
    assert item.sent_at is None


async def test_channel_without_messenger_waits(session):
    parent = await linked_parent(session)
    tg = FakeMessenger()
    await notifications.to_parent(session, parent.id, "привет")

    await deliver_pending(session, {Channel.TELEGRAM: tg})

    pending = await session.scalar(select(Delivery).where(Delivery.channel == Channel.MAX))
    assert pending.sent_at is None and pending.attempts == 0


async def test_broadcast_goes_to_every_account(session):
    await linked_parent(session)
    await parents.get_or_create(session, Channel.MAX, "901")

    assert await notifications.broadcast(session, "новости") == 3
