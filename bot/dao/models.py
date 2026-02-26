from datetime import date
from typing import List, Optional
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import BigInteger, Text, ForeignKey, Date, Integer, Boolean, String
from bot.dao.database import Base


class Parent(Base):
    """Родитель — пользователь Telegram, регистрирующий детей"""
    __tablename__ = 'parents'

    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    username: Mapped[Optional[str]] = mapped_column(String(64))
    first_name: Mapped[Optional[str]] = mapped_column(String(128))
    last_name: Mapped[Optional[str]] = mapped_column(String(128))
    phone: Mapped[Optional[str]] = mapped_column(String(20))

    children: Mapped[List['Child']] = relationship(
        'Child', back_populates='parent', cascade='all, delete-orphan'
    )
    registrations: Mapped[List['Registration']] = relationship(
        'Registration', back_populates='parent', cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f"<Parent id={self.id} tg={self.telegram_id}>"

    @property
    def full_name(self):
        parts = [self.first_name, self.last_name]
        return ' '.join(p for p in parts if p) or 'Не указано'


class Child(Base):
    """Ребёнок, привязанный к родителю"""
    __tablename__ = 'children'

    parent_id: Mapped[int] = mapped_column(ForeignKey('parents.id'), nullable=False)
    first_name: Mapped[str] = mapped_column(String(128), nullable=False)
    last_name: Mapped[str] = mapped_column(String(128), nullable=False)
    birth_date: Mapped[Optional[date]] = mapped_column(Date)
    notes: Mapped[Optional[str]] = mapped_column(Text)  # allergies, special needs etc.

    parent: Mapped['Parent'] = relationship('Parent', back_populates='children')
    registrations: Mapped[List['Registration']] = relationship(
        'Registration', back_populates='child', cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f"<Child id={self.id} name={self.full_name}>"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"


class Event(Base):
    """Событие/смена лагеря"""
    __tablename__ = 'events'

    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    start_date: Mapped[Optional[date]] = mapped_column(Date)
    end_date: Mapped[Optional[date]] = mapped_column(Date)
    price: Mapped[int] = mapped_column(Integer, default=0)  # в рублях
    max_participants: Mapped[Optional[int]] = mapped_column(Integer)  # None = без ограничений
    age_min: Mapped[Optional[int]] = mapped_column(Integer)
    age_max: Mapped[Optional[int]] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    registrations: Mapped[List['Registration']] = relationship(
        'Registration', back_populates='event', cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f"<Event id={self.id} title={self.title}>"

    @property
    def date_range(self) -> str:
        if self.start_date and self.end_date:
            return f"{self.start_date.strftime('%d.%m.%Y')} — {self.end_date.strftime('%d.%m.%Y')}"
        elif self.start_date:
            return f"с {self.start_date.strftime('%d.%m.%Y')}"
        return "Даты не указаны"

    @property
    def age_range(self) -> str:
        if self.age_min and self.age_max:
            return f"{self.age_min}–{self.age_max} лет"
        elif self.age_min:
            return f"от {self.age_min} лет"
        elif self.age_max:
            return f"до {self.age_max} лет"
        return "Без ограничений"


class Registration(Base):
    """Запись на событие.
    
    Регистрация может быть:
    - parent_id + child_id: ребёнок зарегистрирован родителем
    - parent_id + child_id=None: родитель регистрирует себя (если нет детей / разовое событие)
    - Всегда есть event_id
    """
    __tablename__ = 'registrations'

    event_id: Mapped[int] = mapped_column(ForeignKey('events.id'), nullable=False)
    parent_id: Mapped[int] = mapped_column(ForeignKey('parents.id'), nullable=False)
    child_id: Mapped[Optional[int]] = mapped_column(ForeignKey('children.id'), nullable=True)

    # Данные участника (если регистрация "без ребёнка" — записываем напрямую)
    participant_name: Mapped[Optional[str]] = mapped_column(String(256))

    status: Mapped[str] = mapped_column(String(32), default='pending')
    # pending | confirmed | cancelled | waitlist
    comment: Mapped[Optional[str]] = mapped_column(Text)

    event: Mapped['Event'] = relationship('Event', back_populates='registrations')
    parent: Mapped['Parent'] = relationship('Parent', back_populates='registrations')
    child: Mapped[Optional['Child']] = relationship('Child', back_populates='registrations')

    def __repr__(self):
        return f"<Registration id={self.id} event={self.event_id} status={self.status}>"

    @property
    def display_name(self) -> str:
        if self.child:
            return self.child.full_name
        if self.participant_name:
            return self.participant_name
        return "Участник"
