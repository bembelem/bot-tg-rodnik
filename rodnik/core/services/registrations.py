import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from rodnik.core import texts
from rodnik.core.db import utcnow
from rodnik.core.models import (
    Account,
    Event,
    EventKind,
    Registration,
    RegistrationStatus,
    Submitter,
)
from rodnik.core.services import children, events, notifications
from rodnik.core.services.accounts import Recipient


class RegisterError(StrEnum):
    EVENT_NOT_FOUND = "event_not_found"
    EVENT_INACTIVE = "event_inactive"
    CHILD_NOT_FOUND = "child_not_found"
    ALREADY_REGISTERED = "already_registered"
    NO_SLOTS = "no_slots"
    NO_GUARDIAN = "no_guardian"
    BAD_PHONE = "bad_phone"
    NO_CONSENT = "no_consent"
    BAD_AGE = "bad_age"
    AGE_OUT_OF_RANGE = "age_out_of_range"
    BAD_NAME = "bad_name"


@dataclass(frozen=True)
class Guardian:
    """Ответственный взрослый: ему звонит админ."""

    name: str
    phone: str


def normalize_phone(raw: str) -> str | None:
    """Российский номер в виде +7XXXXXXXXXX или None, если это не номер."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]
    if len(digits) != 10:
        return None
    return "+7" + digits


_NAME_WORD = re.compile(r"[A-Za-zА-Яа-яЁё]+(?:[-'’][A-Za-zА-Яа-яЁё]+)*")


def _capitalize(part: str) -> str:
    # смешанный регистр (МакДональд) оставляем как написали
    if part.islower() or part.isupper():
        part = part.lower()
    return part[:1].upper() + part[1:]


def normalize_name(raw: str) -> str | None:
    """ФИО с заглавных букв или None, если это не похоже на ФИО.

    Только буквы, пробелы, дефис и апостроф: «анна-мария иванова» -> «Анна-Мария Иванова».
    """
    words = raw.split()
    if not words or not all(_NAME_WORD.fullmatch(w) for w in words):
        return None
    if sum(c.isalpha() for c in raw) < 2:
        return None
    return " ".join("-".join(_capitalize(p) for p in w.split("-")) for w in words)[:256]


def is_full_name(name: str) -> bool:
    """Фамилия и имя: хотя бы два слова. Проверяют экраны, ядро не требует."""
    return len(name.split()) >= 2


def full_name(raw: str) -> str | None:
    """ФИО для экранов: нормализованное и из двух слов или None."""
    name = normalize_name(raw)
    return name if name and is_full_name(name) else None


class RegistrationError(Exception):
    def __init__(self, reason: RegisterError) -> None:
        super().__init__(reason)
        self.reason = reason


_WITH_DETAILS = (
    selectinload(Registration.event),
    selectinload(Registration.child),
    selectinload(Registration.account).selectinload(Account.identities),
)


async def register(
    session: AsyncSession,
    account_id: int,
    event_id: int,
    *,
    guardian: Guardian,
    submitted_by: Submitter,
    consent: bool,
    child_id: int | None = None,
    participant_name: str | None = None,
    age_at_start: int | None = None,
    city: str | None = None,
    first_time: bool | None = None,
    comment: str | None = None,
    companions: Sequence[str] = (),
    admins: Collection[Recipient] = (),
) -> Registration:
    """Принимает заявку на ребенка из профиля или другого участника и уведомляет админов.

    Заявку может подать кто угодно, в том числе сам участник, но контакт ответственного
    взрослого и согласие на обработку данных обязательны. Бросает RegistrationError.
    """
    if (child_id is None) == (participant_name is None):
        raise ValueError("нужен ровно один из child_id и participant_name")
    if not consent:
        raise RegistrationError(RegisterError.NO_CONSENT)
    if not guardian.name.strip():
        raise RegistrationError(RegisterError.NO_GUARDIAN)
    guardian_name = normalize_name(guardian.name)
    if guardian_name is None:
        raise RegistrationError(RegisterError.BAD_NAME)
    guardian_phone = normalize_phone(guardian.phone)
    if guardian_phone is None:
        raise RegistrationError(RegisterError.BAD_PHONE)
    if age_at_start is not None and not 1 <= age_at_start <= 99:
        raise RegistrationError(RegisterError.BAD_AGE)

    event = await events.get(session, event_id)
    if event is None:
        raise RegistrationError(RegisterError.EVENT_NOT_FOUND)
    if not event.is_active:
        raise RegistrationError(RegisterError.EVENT_INACTIVE)
    if age_at_start is not None and not event.fits_age(age_at_start):
        raise RegistrationError(RegisterError.AGE_OUT_OF_RANGE)

    active_on_event = (
        Registration.event_id == event_id,
        Registration.status != RegistrationStatus.CANCELLED,
    )
    if child_id is not None:
        child = await children.get_owned(session, account_id, child_id)
        if child is None:
            raise RegistrationError(RegisterError.CHILD_NOT_FOUND)
        participant = child.full_name
        already = await session.scalar(
            select(func.count(Registration.id)).where(
                *active_on_event, Registration.child_id == child_id
            )
        )
    else:
        participant_name = normalize_name(participant_name)
        if participant_name is None:
            raise RegistrationError(RegisterError.BAD_NAME)
        participant = participant_name
        # сравниваем в Python: lower() в SQLite не понимает кириллицу
        names = await session.scalars(
            select(Registration.participant_name).where(
                *active_on_event,
                Registration.account_id == account_id,
                Registration.child_id.is_(None),
            )
        )
        already = any(n and n.strip().casefold() == participant_name.casefold() for n in names)
    if already:
        raise RegistrationError(RegisterError.ALREADY_REGISTERED)

    # сопровождающие родители только на сменах с родителями, не больше двух
    going = [normalize_name(c) for c in companions if c and c.strip()]
    if None in going:
        raise RegistrationError(RegisterError.BAD_NAME)
    if not event.with_parents:
        going = []
    if len(going) > 2:
        raise ValueError("не больше двух сопровождающих")
    left = await events.slots_left(session, event)
    initial_status = (
        RegistrationStatus.WAITLIST
        if left is not None and left < 1 + len(going)
        else RegistrationStatus.PENDING
    )

    reg = Registration(
        event_id=event_id,
        account_id=account_id,
        child_id=child_id,
        participant_name=participant_name,
        status=initial_status,
        comment=comment,
        guardian_name=guardian_name,
        guardian_phone=guardian_phone,
        submitted_by=submitted_by,
        consent_at=utcnow(),
        age_at_start=age_at_start,
        city=city.strip() if city else None,
        first_time=first_time,
        companion1=going[0] if going else None,
        companion2=going[1] if len(going) > 1 else None,
    )
    session.add(reg)
    await session.flush()

    await notifications.to_admins(session, admins, texts.new_registration(event, participant, reg))
    return reg


async def last_contact(
    session: AsyncSession, account_id: int, kind: EventKind | None = None
) -> Guardian | None:
    """Контакт из последней заявки заявителя, чтобы подставить в новую.

    Для смены берем только родителя из прошлых смен. Для мероприятия нужен сам заявитель:
    его контакт с мероприятий или со смены, где он подавал заявку как родитель.
    """
    query = select(Registration).where(
        Registration.account_id == account_id, Registration.guardian_phone.is_not(None)
    )
    if kind is not None:
        query = query.join(Event, Registration.event_id == Event.id)
    if kind == EventKind.SHIFT:
        query = query.where(Event.kind == EventKind.SHIFT)
    elif kind == EventKind.EVENT:
        query = query.where(
            or_(Event.kind == EventKind.EVENT, Registration.submitted_by == Submitter.GUARDIAN)
        )
    reg = await session.scalar(
        query.order_by(Registration.created_at.desc(), Registration.id.desc()).limit(1)
    )
    if reg is None or not reg.guardian_name:
        return None
    return Guardian(reg.guardian_name, reg.guardian_phone)


async def past_participants(session: AsyncSession, account_id: int) -> list[str]:
    """Имена детей из прошлых заявок заявителя на смены, новые первыми, без повторов."""
    regs = await session.scalars(
        select(Registration)
        .options(selectinload(Registration.event), selectinload(Registration.child))
        .where(Registration.account_id == account_id)
        .order_by(Registration.created_at.desc(), Registration.id.desc())
    )
    names: dict[str, str] = {}
    for reg in regs:
        if reg.event.is_shift:
            name = reg.display_name.strip()
            names.setdefault(name.casefold(), name)
    return list(names.values())


async def list_for_account(
    session: AsyncSession, account_id: int, include_cancelled: bool = False
) -> list[Registration]:
    query = (
        select(Registration)
        .options(*_WITH_DETAILS)
        .where(Registration.account_id == account_id)
        .order_by(Registration.created_at)
    )
    if not include_cancelled:
        query = query.where(Registration.status != RegistrationStatus.CANCELLED)
    return list(await session.scalars(query))


async def get_for_account(
    session: AsyncSession, account_id: int, reg_id: int
) -> Registration | None:
    return await session.scalar(
        select(Registration)
        .options(*_WITH_DETAILS)
        .where(Registration.id == reg_id, Registration.account_id == account_id)
    )


async def cancel_own(session: AsyncSession, account_id: int, reg_id: int) -> bool:
    reg = await get_for_account(session, account_id, reg_id)
    if reg is None:
        return False
    reg.status = RegistrationStatus.CANCELLED
    await session.flush()
    return True


async def delete(session: AsyncSession, reg_id: int) -> bool:
    """Удаляет запись (действие админа). Место освобождается, заявителю ничего не уходит."""
    reg = await session.get(Registration, reg_id)
    if reg is None:
        return False
    await session.delete(reg)
    await session.flush()
    return True


async def get_full(session: AsyncSession, reg_id: int) -> Registration | None:
    """Для админки: запись с событием, ребенком и родителем."""
    return await session.scalar(
        select(Registration).options(*_WITH_DETAILS).where(Registration.id == reg_id)
    )


async def list_for_event(session: AsyncSession, event_id: int) -> list[Registration]:
    result = await session.scalars(
        select(Registration)
        .options(*_WITH_DETAILS)
        .where(
            Registration.event_id == event_id,
            Registration.status != RegistrationStatus.CANCELLED,
        )
        .order_by(Registration.created_at)
    )
    return list(result)


async def list_all(session: AsyncSession) -> list[Registration]:
    """Все неотмененные записи на все события, по дате записи. Для отчетов."""
    result = await session.scalars(
        select(Registration)
        .options(*_WITH_DETAILS)
        .where(Registration.status != RegistrationStatus.CANCELLED)
        .order_by(Registration.created_at, Registration.id)
    )
    return list(result)


async def set_status(
    session: AsyncSession, reg_id: int, status: RegistrationStatus
) -> Registration | None:
    """Меняет статус (действие админа) и уведомляет родителя во всех мессенджерах.

    Если после подтверждения заявки свободных мест больше не хватает для оставшихся
    неподтвержденных заявок на это событие, они автоматически переводятся в лист ожидания.
    """
    reg = await get_full(session, reg_id)
    if reg is None:
        return None
    reg.status = status
    await session.flush()
    await notifications.to_account(session, reg.account_id, texts.status_changed(reg))

    if status == RegistrationStatus.CONFIRMED:
        left = await events.slots_left(session, reg.event)
        if left is not None:
            pending = list(
                await session.scalars(
                    select(Registration)
                    .options(*_WITH_DETAILS)
                    .where(
                        Registration.event_id == reg.event_id,
                        Registration.id != reg.id,
                        Registration.status == RegistrationStatus.PENDING,
                    )
                )
            )
            moved = [r for r in pending if r.seats > left]
            for other in moved:
                other.status = RegistrationStatus.WAITLIST
            if moved:
                await session.flush()
                for other in moved:
                    await notifications.to_account(
                        session, other.account_id, texts.status_changed(other)
                    )
    return reg


async def stats(session: AsyncSession) -> dict[str, int]:
    rows = await session.execute(
        select(Registration.status, func.count()).group_by(Registration.status)
    )
    by_status = dict(rows.tuples().all())
    return {
        "total": sum(by_status.values()),
        "confirmed": by_status.get(RegistrationStatus.CONFIRMED, 0),
        "pending": by_status.get(RegistrationStatus.PENDING, 0),
    }
