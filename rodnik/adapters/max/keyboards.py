"""Экран бота: текст и inline-клавиатура в формате MAX."""

from dataclasses import dataclass, field

Button = dict
Rows = list[list[Button]]


def button(text: str, payload: str) -> Button:
    return {"type": "callback", "text": text, "payload": payload}


def link(text: str, url: str) -> Button:
    return {"type": "link", "text": text, "url": url}


@dataclass
class Screen:
    text: str
    rows: Rows = field(default_factory=list)

    def body(self) -> dict:
        """NewMessageBody. Пустой attachments убирает старую клавиатуру при правке."""
        attachments = []
        if self.rows:
            attachments.append({"type": "inline_keyboard", "payload": {"buttons": self.rows}})
        return {"text": self.text[:4000], "attachments": attachments}


def home_button() -> list[Button]:
    return [button("🏠 Главное меню", "home")]


def back(payload: str, text: str = "⬅️ Назад") -> list[Button]:
    return [button(text, payload)]
