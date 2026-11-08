"""Разбор апдейтов MAX в простые объекты. Без сети, чтобы проверять тестами."""

from dataclasses import dataclass
from enum import StrEnum


class Kind(StrEnum):
    START = "start"  # bot_started: кнопка «Начать»
    TEXT = "text"  # message_created в личке
    CALLBACK = "callback"  # message_callback: нажатие inline-кнопки


@dataclass(frozen=True)
class User:
    user_id: int
    first_name: str | None = None
    last_name: str | None = None
    username: str | None = None


@dataclass(frozen=True)
class Incoming:
    kind: Kind
    user: User
    text: str = ""
    # payload нажатой кнопки
    payload: str = ""
    callback_id: str | None = None
    # id сообщения с кнопками, его можно отредактировать
    message_id: str | None = None
    sticker_code: str | None = None


def _user(raw: dict | None) -> User | None:
    if not raw or raw.get("user_id") is None or raw.get("is_bot"):
        return None
    return User(
        user_id=int(raw["user_id"]),
        first_name=raw.get("first_name") or None,
        last_name=raw.get("last_name") or None,
        username=raw.get("username") or None,
    )


def parse(update: dict) -> Incoming | None:
    """Апдейт, который бот обрабатывает, или None для остальных."""
    kind = update.get("update_type")
    if kind == "bot_started":
        user = _user(update.get("user"))
        return user and Incoming(Kind.START, user, payload=update.get("payload") or "")

    if kind == "message_created":
        message = update.get("message") or {}
        # бот работает только в личке
        if (message.get("recipient") or {}).get("chat_type") not in (None, "dialog"):
            return None
        user = _user(message.get("sender"))
        body = message.get("body") or {}
        sticker_code = None
        for attachment in body.get("attachments") or []:
            if attachment.get("type") != "sticker":
                continue
            payload = attachment.get("payload") or {}
            sticker_code = payload.get("code") or payload.get("url")
            break
        return user and Incoming(
            Kind.TEXT,
            user,
            text=(body.get("text") or "").strip(),
            message_id=body.get("mid"),
            sticker_code=sticker_code,
        )

    if kind == "message_callback":
        callback = update.get("callback") or {}
        user = _user(callback.get("user"))
        body = (update.get("message") or {}).get("body") or {}
        return user and Incoming(
            Kind.CALLBACK,
            user,
            payload=callback.get("payload") or "",
            callback_id=callback.get("callback_id"),
            message_id=body.get("mid"),
        )
    return None
