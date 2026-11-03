"""Правила заявки: кто угодно может подать, но со взрослым и согласием."""

import pytest
from sqlalchemy import select

from rodnik.core.models import Channel, Delivery, Submitter
from rodnik.core.services import registrations
from rodnik.core.services.registrations import (
    Guardian,
    RegisterError,
    RegistrationError,
    normalize_phone,
)

ADMINS = {(Channel.TELEGRAM, "1")}
MOM = Guardian("Анна Иванова", "8 (900) 123-45-67")


async def submit(session, account, event, **overrides):
    form = {
        "participant_name": "Петя Иванов",
        "guardian": MOM,
        "submitted_by": Submitter.GUARDIAN,
        "consent": True,
    }
    form.update(overrides)
    return await registrations.register(session, account.id, event.id, **form)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+7 900 123-45-67", "+79001234567"),
        ("8 (900) 123 45 67", "+79001234567"),
        ("9001234567", "+79001234567"),
        ("12345", None),
        ("", None),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


async def test_child_can_submit_with_guardian_contact(session, account, event):
    reg = await submit(
        session,
        account,
        event,
        submitted_by=Submitter.PARTICIPANT,
        age_at_start=13,
        city="Корсаков",
        first_time=True,
    )

    assert reg.submitted_by == Submitter.PARTICIPANT
    assert reg.guardian_name == "Анна Иванова"
    assert reg.guardian_phone == "+79001234567"
    assert reg.consent_at is not None
    assert (reg.age_at_start, reg.city, reg.first_time) == (13, "Корсаков", True)


async def test_admin_is_warned_when_not_guardian_submits(session, account, event):
    await submit(session, account, event, submitted_by=Submitter.PARTICIPANT, admins=ADMINS)

    text = await session.scalar(select(Delivery.text))
    assert "Анна Иванова, +79001234567" in text
    assert "не родитель" in text


async def test_guardian_submission_has_no_warning(session, account, event):
    await submit(session, account, event, admins=ADMINS)

    assert "не родитель" not in await session.scalar(select(Delivery.text))


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"consent": False}, RegisterError.NO_CONSENT),
        ({"guardian": Guardian("  ", "+79001234567")}, RegisterError.NO_GUARDIAN),
        ({"guardian": Guardian("Анна", "123")}, RegisterError.BAD_PHONE),
        ({"age_at_start": 0}, RegisterError.BAD_AGE),
    ],
)
async def test_incomplete_application_is_rejected(session, account, event, overrides, reason):
    with pytest.raises(RegistrationError) as err:
        await submit(session, account, event, **overrides)

    assert err.value.reason == reason
    assert await registrations.list_for_account(session, account.id) == []
