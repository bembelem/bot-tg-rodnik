"""Справочные тексты и сохранение телефона в профиль."""

import re

from rodnik.core import texts
from rodnik.core.services import accounts
from rodnik.core.services.registrations import RegisterError


def test_every_register_error_has_text():
    assert set(texts.REGISTER_ERRORS) == {e.value for e in RegisterError}


def test_texts_are_plain():
    # их получают и Telegram, и MAX, поэтому без HTML и Markdown
    plain = [texts.ABOUT, texts.SHIFTS, texts.PRICES, texts.INCLUDED, texts.HOW_TO_JOIN]
    plain += [texts.CONTACTS, texts.next_steps(True), texts.link_code("A1B2C3", 10)]
    plain += [*texts.REGISTER_ERRORS.values(), *texts.LINK_RESULTS.values()]
    for text in plain:
        assert not re.search(r"</?\w+>|\*\*|__", text), text


def test_next_steps_depend_on_experience():
    assert "собеседование" in texts.next_steps(True)
    assert "собеседование" in texts.next_steps(None)
    assert "взнос" in texts.next_steps(False)


async def test_set_phone_normalizes(session, account):
    assert await accounts.set_phone(session, account, "8 (900) 123-45-67") == "+79001234567"
    assert account.phone == "+79001234567"


async def test_set_phone_ignores_garbage(session, account):
    assert await accounts.set_phone(session, account, "позвоните маме") is None
    assert account.phone is None
