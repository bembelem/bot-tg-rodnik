from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    TIMESTAMP,
    Boolean,
    Date,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rodnik.core.db import Base


class Channel(StrEnum):
    TELEGRAM = "telegram"
    MAX = "max"


class RegistrationStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    WAITLIST = "waitlist"
    CANCELLED = "cancelled"


class EventKind(StrEnum):
    SHIFT = "shift"  # смена: записывают ребенка, нужен родитель
    EVENT = "event"  # мероприятие: записывается сам человек


# занимают место на событии только подтвержденные администратором заявки
ACTIVE_STATUSES = (RegistrationStatus.CONFIRMED,)


class Submitter(StrEnum):
    """Кто подал заявку."""

    GUARDIAN = "guardian"  # родитель или законный представитель
    PARTICIPANT = "participant"  # сам участник, например подросток
    OTHER = "other"  # другой человек: родственник, знакомый


class Account(Base):
    """Заявитель: тот, кто пишет боту. Не обязательно родитель.

    Привязан к мессенджерам через Identity.
    Контакт ответственного взрослого хранится в каждой записи.
    """

    __tablename__ = "accounts"

    username: Mapped[str | None] = mapped_column(String(64))
    first_name: Mapped[str | None] = mapped_column(String(128))
    last_name: Mapped[str | None] = mapped_column(String(128))
    phone: Mapped[str | None] = mapped_column(String(20))

    identities: Mapped[list["Identity"]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )
    children: Mapped[list["Child"]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )
    registrations: Mapped[list["Registration"]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )

    @property
    def full_name(self) -> str:
        parts = [self.first_name, self.last_name]
        return " ".join(p for p in parts if p) or "Не указано"


class Identity(Base):
    """Аккаунт родителя в конкретном мессенджере."""

    __tablename__ = "identities"
    __table_args__ = (UniqueConstraint("channel", "external_id"),)

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16))
    # id пользователя в мессенджере, в личке совпадает с id чата
    external_id: Mapped[str] = mapped_column(String(64))

    account: Mapped[Account] = relationship(back_populates="identities")


class Child(Base):
    __tablename__ = "children"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    first_name: Mapped[str] = mapped_column(String(128))
    last_name: Mapped[str] = mapped_column(String(128))
    birth_date: Mapped[date | None] = mapped_column(Date)
    # аллергии, особенности здоровья
    notes: Mapped[str | None] = mapped_column(Text)

    account: Mapped[Account] = relationship(back_populates="children")
    registrations: Mapped[list["Registration"]] = relationship(
        back_populates="child", cascade="all, delete-orphan"
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class Event(Base):
    """Событие или смена лагеря."""

    __tablename__ = "events"

    kind: Mapped[EventKind] = mapped_column(String(16), default=EventKind.SHIFT)
    title: Mapped[str] = mapped_column(String(256))
    description: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    # в рублях
    price: Mapped[int] = mapped_column(Integer, default=0)
    # None = без ограничений
    max_participants: Mapped[int | None] = mapped_column(Integer)
    age_min: Mapped[int | None] = mapped_column(Integer)
    age_max: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # смена, куда с ребенком могут поехать родители: до двух в одной заявке
    with_parents: Mapped[bool] = mapped_column(Boolean, default=False)
    # адрес картинки карточки; None: свободная из набора по умолчанию
    image: Mapped[str | None] = mapped_column(String(256))

    registrations: Mapped[list["Registration"]] = relationship(
        back_populates="event", cascade="all, delete-orphan"
    )

    @property
    def is_shift(self) -> bool:
        return self.kind == EventKind.SHIFT

    def fits_age(self, age: int) -> bool:
        """Возраст в границах события. Пустая граница значит без ограничения."""
        return (self.age_min is None or age >= self.age_min) and (
            self.age_max is None or age <= self.age_max
        )

    @property
    def date_range(self) -> str:
        if self.start_date and self.end_date:
            return f"{self.start_date:%d.%m.%Y} — {self.end_date:%d.%m.%Y}"
        if self.start_date:
            return f"с {self.start_date:%d.%m.%Y}"
        return "Даты не указаны"

    @property
    def age_range(self) -> str:
        if self.age_min and self.age_max:
            return f"{self.age_min}–{self.age_max} лет"
        if self.age_min:
            return f"от {self.age_min} лет"
        if self.age_max:
            return f"до {self.age_max} лет"
        return "Без ограничений"


class Registration(Base):
    """Заявка на событие: ребенок из профиля (child_id) или другой участник (participant_name)."""

    __tablename__ = "registrations"

    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"))
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    child_id: Mapped[int | None] = mapped_column(ForeignKey("children.id"))
    participant_name: Mapped[str | None] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(32), default=RegistrationStatus.PENDING)
    comment: Mapped[str | None] = mapped_column(Text)

    # ответственный взрослый, обязателен при любом заявителе
    guardian_name: Mapped[str] = mapped_column(String(256))
    guardian_phone: Mapped[str] = mapped_column(String(20))
    submitted_by: Mapped[str] = mapped_column(String(16), default=Submitter.GUARDIAN)
    # согласие на обработку персональных данных; у заявок до 2026-11 не спрашивалось
    consent_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)

    # анкета из BotMan
    age_at_start: Mapped[int | None] = mapped_column(Integer)
    city: Mapped[str | None] = mapped_column(String(128))
    first_time: Mapped[bool | None] = mapped_column(Boolean)

    # заполняет админ
    paid: Mapped[bool] = mapped_column(Boolean, default=False)
    admin_comment: Mapped[str | None] = mapped_column(Text)
    # родители, которые едут вместе с ребенком (смена with_parents)
    companion1: Mapped[str | None] = mapped_column(String(256))
    companion2: Mapped[str | None] = mapped_column(String(256))

    event: Mapped[Event] = relationship(back_populates="registrations")
    account: Mapped[Account] = relationship(back_populates="registrations")
    child: Mapped[Child | None] = relationship(back_populates="registrations")

    @property
    def companions(self) -> list[str]:
        return [c for c in (self.companion1, self.companion2) if c]

    @property
    def seats(self) -> int:
        """Мест занимает заявка: ребенок и сопровождающие родители."""
        return 1 + len(self.companions)

    @property
    def display_name(self) -> str:
        if self.child:
            return self.child.full_name
        return self.participant_name or "Участник"


class LinkCode(Base):
    """Одноразовый код для привязки второго мессенджера."""

    __tablename__ = "link_codes"

    code: Mapped[str] = mapped_column(String(16), unique=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP)


class Delivery(Base):
    """Сообщение в очереди на отправку в конкретный мессенджер."""

    __tablename__ = "deliveries"

    channel: Mapped[str] = mapped_column(String(16))
    external_id: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)
    last_error: Mapped[str | None] = mapped_column(Text)


class BotContent(Base):
    """Редактируемый контент справки для Telegram и MAX."""

    __tablename__ = "bot_content"

    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(128))
    value: Mapped[str] = mapped_column(Text)
