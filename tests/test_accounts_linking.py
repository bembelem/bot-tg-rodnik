from datetime import timedelta

from helpers import FORM

from rodnik.core.db import utcnow
from rodnik.core.models import Channel
from rodnik.core.services import accounts, children, linking, registrations
from rodnik.core.services.linking import LinkResult


async def test_get_or_create_is_idempotent(session):
    first, created = await accounts.get_or_create(session, Channel.TELEGRAM, "1")
    again, created_again = await accounts.get_or_create(session, Channel.TELEGRAM, "1")

    assert created and not created_again
    assert first.id == again.id


async def test_link_new_messenger(session, account):
    code = await linking.create_code(session, account.id)

    result = await linking.redeem_code(session, code.lower(), Channel.MAX, "900")

    assert result == LinkResult.LINKED
    found = await accounts.get_by_identity(session, Channel.MAX, "900")
    assert found.id == account.id


async def test_link_code_is_single_use(session, account):
    code = await linking.create_code(session, account.id)
    await linking.redeem_code(session, code, Channel.MAX, "900")

    assert await linking.redeem_code(session, code, Channel.MAX, "901") == LinkResult.INVALID


async def test_expired_code_is_rejected(session, account):
    code = await linking.create_code(session, account.id, now=utcnow() - timedelta(minutes=11))

    assert await linking.redeem_code(session, code, Channel.MAX, "900") == LinkResult.INVALID
    assert await accounts.get_by_identity(session, Channel.MAX, "900") is None


async def test_redeem_own_code_from_same_account(session, account):
    code = await linking.create_code(session, account.id)

    result = await linking.redeem_code(session, code, Channel.TELEGRAM, "100")

    assert result == LinkResult.ALREADY_LINKED


async def test_link_merges_existing_max_account(session, account, event):
    max_account, _ = await accounts.get_or_create(session, Channel.MAX, "900")
    child = await children.add(session, max_account.id, "Петя", "Иванов")
    await registrations.register(session, max_account.id, event.id, child_id=child.id, **FORM)

    code = await linking.create_code(session, account.id)
    await linking.redeem_code(session, code, Channel.MAX, "900")

    assert [c.id for c in await children.list_for_account(session, account.id)] == [child.id]
    assert len(await registrations.list_for_account(session, account.id)) == 1
    assert len(await accounts.identities_of(session, account.id)) == 2
    assert (await accounts.get_by_identity(session, Channel.MAX, "900")).id == account.id


async def test_admin_rights_follow_linked_account(session, account):
    admins = {(Channel.TELEGRAM, "100")}
    code = await linking.create_code(session, account.id)
    await linking.redeem_code(session, code, Channel.MAX, "900")

    max_side = await accounts.get_by_identity(session, Channel.MAX, "900")

    assert await accounts.is_admin(session, max_side.id, admins)


async def test_stats_counts_new_accounts(session, account):
    assert (await accounts.stats(session))["total"] == 1
