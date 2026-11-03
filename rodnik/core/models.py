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


# занимают место на событии
ACTIVE_STATUSES = (RegistrationStatus.PENDING, RegistrationStatus.CONFIRMED)


class Parent(Base):
    """Родитель. Может быть привязан к нескольким мессенджерам через Identity."""

    __tablename__ = "parents"

    username: Mapped[str | None] = mapped_column(String(64))
    first_name: Mapped[str | None] = mapped_column(String(128))
    last_name: Mapped[str | None] = mapped_column(String(128))
    phone: Mapped[str | None] = mapped_column(String(20))

    identities: Mapped[list["Identity"]] = relationship(
        back_populates="parent", cascade="all, delete-orphan"
    )
    children: Mapped[list["Child"]] = relationship(
        back_populates="parent", cascade="all, delete-orphan"
    )
    registrations: Mapped[list["Registration"]] = relationship(
        back_populates="parent", cascade="all, delete-orphan"
    )

    @property
    def full_name(self) -> str:
        parts = [self.first_name, self.last_name]
        return " ".join(p for p in parts if p) or "Не указано"


class Identity(Base):
    """Аккаунт родителя в конкретном мессенджере."""

    __tablename__ = "identities"
    __table_args__ = (UniqueConstraint("channel", "external_id"),)

    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16))
    # id пользователя в мессенджере, в личке совпадает с id чата
    external_id: Mapped[str] = mapped_column(String(64))

    parent: Mapped[Parent] = relationship(back_populates="identities")


class Child(Base):
    __tablename__ = "children"

    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.id"))
    first_name: Mapped[str] = mapped_column(String(128))
    last_name: Mapped[str] = mapped_column(String(128))
    birth_date: Mapped[date | None] = mapped_column(Date)
    # аллергии, особенности здоровья
    notes: Mapped[str | None] = mapped_column(Text)

    parent: Mapped[Parent] = relationship(back_populates="children")
    registrations: Mapped[list["Registration"]] = relationship(
        back_populates="child", cascade="all, delete-orphan"
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class Event(Base):
    """Событие или смена лагеря."""

    __tablename__ = "events"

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

    registrations: Mapped[list["Registration"]] = relationship(
        back_populates="event", cascade="all, delete-orphan"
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
    """Запись на событие: ребенок из профиля (child_id) или другой участник (participant_name)."""

    __tablename__ = "registrations"

    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"))
    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.id"))
    child_id: Mapped[int | None] = mapped_column(ForeignKey("children.id"))
    participant_name: Mapped[str | None] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(32), default=RegistrationStatus.PENDING)
    comment: Mapped[str | None] = mapped_column(Text)

    event: Mapped[Event] = relationship(back_populates="registrations")
    parent: Mapped[Parent] = relationship(back_populates="registrations")
    child: Mapped[Child | None] = relationship(back_populates="registrations")

    @property
    def display_name(self) -> str:
        if self.child:
            return self.child.full_name
        return self.participant_name or "Участник"


class LinkCode(Base):
    """Одноразовый код для привязки второго мессенджера."""

    __tablename__ = "link_codes"

    code: Mapped[str] = mapped_column(String(16), unique=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.id"))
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
