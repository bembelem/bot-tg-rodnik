from datetime import timedelta

from rodnik.core.db import utcnow
from rodnik.core.models import Channel
from rodnik.core.services import children, linking, parents, registrations
from rodnik.core.services.linking import LinkResult


async def test_get_or_create_is_idempotent(session):
    first, created = await parents.get_or_create(session, Channel.TELEGRAM, "1")
    again, created_again = await parents.get_or_create(session, Channel.TELEGRAM, "1")

    assert created and not created_again
    assert first.id == again.id


async def test_link_new_messenger(session, parent):
    code = await linking.create_code(session, parent.id)

    result = await linking.redeem_code(session, code.lower(), Channel.MAX, "900")

    assert result == LinkResult.LINKED
    found = await parents.get_by_identity(session, Channel.MAX, "900")
    assert found.id == parent.id


async def test_link_code_is_single_use(session, parent):
    code = await linking.create_code(session, parent.id)
    await linking.redeem_code(session, code, Channel.MAX, "900")

    assert await linking.redeem_code(session, code, Channel.MAX, "901") == LinkResult.INVALID


async def test_expired_code_is_rejected(session, parent):
    code = await linking.create_code(session, parent.id, now=utcnow() - timedelta(minutes=11))

    assert await linking.redeem_code(session, code, Channel.MAX, "900") == LinkResult.INVALID
    assert await parents.get_by_identity(session, Channel.MAX, "900") is None


async def test_redeem_own_code_from_same_account(session, parent):
    code = await linking.create_code(session, parent.id)

    result = await linking.redeem_code(session, code, Channel.TELEGRAM, "100")

    assert result == LinkResult.ALREADY_LINKED


async def test_link_merges_existing_max_parent(session, parent, event):
    max_parent, _ = await parents.get_or_create(session, Channel.MAX, "900")
    child = await children.add(session, max_parent.id, "Петя", "Иванов")
    await registrations.register(session, max_parent.id, event.id, child_id=child.id)

    code = await linking.create_code(session, parent.id)
    await linking.redeem_code(session, code, Channel.MAX, "900")

    assert [c.id for c in await children.list_for_parent(session, parent.id)] == [child.id]
    assert len(await registrations.list_for_parent(session, parent.id)) == 1
    assert len(await parents.identities_of(session, parent.id)) == 2
    assert (await parents.get_by_identity(session, Channel.MAX, "900")).id == parent.id


async def test_admin_rights_follow_linked_account(session, parent):
    admins = {(Channel.TELEGRAM, "100")}
    code = await linking.create_code(session, parent.id)
    await linking.redeem_code(session, code, Channel.MAX, "900")

    max_side = await parents.get_by_identity(session, Channel.MAX, "900")

    assert await parents.is_admin(session, max_side.id, admins)


async def test_stats_counts_new_parents(session, parent):
    assert (await parents.stats(session))["total"] == 1
