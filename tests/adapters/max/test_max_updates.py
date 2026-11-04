"""Разбор апдейтов на примерах по схеме MAX (docs/max-api.md)."""

from rodnik.adapters.max.updates import Incoming, Kind, User, parse

SENDER = {
    "user_id": 42,
    "first_name": "Анна",
    "last_name": None,
    "username": "anna",
    "is_bot": False,
    "last_activity_time": 1700000000000,
}


def test_bot_started():
    update = {
        "update_type": "bot_started",
        "timestamp": 1700000000000,
        "chat_id": 555,
        "user": SENDER,
        "payload": None,
        "user_locale": "ru",
    }
    assert parse(update) == Incoming(Kind.START, User(42, "Анна", None, "anna"))


def test_message_created_in_dialog():
    update = {
        "update_type": "message_created",
        "timestamp": 1700000000000,
        "message": {
            "sender": SENDER,
            "recipient": {"chat_id": 555, "chat_type": "dialog", "user_id": 7},
            "timestamp": 1700000000000,
            "body": {"mid": "mid.1", "seq": 1, "text": "  /link A1B2C3 ", "attachments": None},
        },
    }
    inc = parse(update)
    assert inc.kind == Kind.TEXT
    assert inc.user.user_id == 42
    assert inc.text == "/link A1B2C3"
    assert inc.message_id == "mid.1"


def test_message_without_text():
    update = {
        "update_type": "message_created",
        "timestamp": 1,
        "message": {
            "sender": SENDER,
            "recipient": {"chat_id": 555, "chat_type": "dialog"},
            "body": {"mid": "mid.2", "seq": 2, "text": None, "attachments": [{"type": "sticker"}]},
        },
    }
    assert parse(update).text == ""


def test_message_in_group_chat_ignored():
    update = {
        "update_type": "message_created",
        "timestamp": 1,
        "message": {
            "sender": SENDER,
            "recipient": {"chat_id": -100, "chat_type": "chat"},
            "body": {"mid": "mid.3", "seq": 3, "text": "привет"},
        },
    }
    assert parse(update) is None


def test_message_from_bot_ignored():
    update = {
        "update_type": "message_created",
        "timestamp": 1,
        "message": {
            "sender": {**SENDER, "is_bot": True},
            "recipient": {"chat_id": 555, "chat_type": "dialog"},
            "body": {"mid": "mid.4", "seq": 4, "text": "эхо"},
        },
    }
    assert parse(update) is None


def test_message_callback():
    update = {
        "update_type": "message_callback",
        "timestamp": 1700000000000,
        "callback": {
            "timestamp": 1700000000000,
            "callback_id": "cb.1",
            "payload": "ev:3",
            "user": SENDER,
        },
        "message": {
            "sender": {"user_id": 7, "first_name": "Родник", "is_bot": True},
            "recipient": {"chat_id": 555, "chat_type": "dialog", "user_id": 42},
            "timestamp": 1700000000000,
            "body": {
                "mid": "mid.bot",
                "seq": 5,
                "text": "Ближайшие события",
                "attachments": [
                    {
                        "type": "inline_keyboard",
                        "payload": {
                            "buttons": [[{"type": "callback", "text": "Смена", "payload": "ev:3"}]]
                        },
                    }
                ],
            },
        },
        "user_locale": "ru",
    }
    inc = parse(update)
    assert inc == Incoming(
        Kind.CALLBACK,
        User(42, "Анна", None, "anna"),
        payload="ev:3",
        callback_id="cb.1",
        message_id="mid.bot",
    )


def test_callback_with_deleted_message():
    update = {
        "update_type": "message_callback",
        "timestamp": 1,
        "callback": {"timestamp": 1, "callback_id": "cb.2", "payload": "home", "user": SENDER},
        "message": None,
    }
    inc = parse(update)
    assert inc.payload == "home"
    assert inc.message_id is None


def test_other_updates_ignored():
    assert parse({"update_type": "bot_stopped", "timestamp": 1, "user": SENDER}) is None
    assert parse({"update_type": "message_edited", "timestamp": 1}) is None
    assert parse({}) is None
