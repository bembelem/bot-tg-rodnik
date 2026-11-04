"""Строки отчета для Google Таблицы. Без сети: только данные из БД."""

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.core.models import Event, Registration, RegistrationStatus
from rodnik.core.services import events, registrations
from rodnik.core.texts import STATUS_LABELS, SUBMITTER_LABELS

NOTE = (
    "Таблица обновляется автоматически, правки здесь будут перезаписаны. "
    "Изменения вносите в админке"
)
ALL_TITLE = "Все записи"
# ограничение Google на длину названия листа
MAX_TITLE = 100

HEADER = [
    "id",
    "Событие",
    "Участник",
    "Возраст",
    "Город",
    "Впервые",
    "Ответственный взрослый",
    "Телефон",
    "Едут с ребенком",
    "Кто подал",
    "Статус",
    "Оплачено",
    "Комментарий админа",
    "Дата записи",
]

Cell = str | int


@dataclass(frozen=True)
class Sheet:
    title: str
    # пометка, заголовок, затем по строке на запись
    rows: list[list[Cell]]


def yes_no(value: bool | None) -> str:
    return "" if value is None else ("да" if value else "нет")


def row(r: Registration) -> list[Cell]:
    return [
        r.id,
        r.event.title,
        r.display_name,
        r.age_at_start or "",
        r.city or "",
        yes_no(r.first_time),
        r.guardian_name,
        r.guardian_phone,
        ", ".join(r.companions),
        SUBMITTER_LABELS.get(r.submitted_by, r.submitted_by),
        STATUS_LABELS.get(r.status, r.status),
        yes_no(r.paid),
        r.admin_comment or "",
        f"{r.created_at:%d.%m.%Y %H:%M}" if r.created_at else "",
    ]


def _sheet(title: str, regs: Iterable[Registration]) -> Sheet:
    return Sheet(title, [[NOTE], HEADER, *(row(r) for r in regs)])


def build_sheets(active_events: Iterable[Event], regs: Iterable[Registration]) -> list[Sheet]:
    """Лист «Все записи» и по листу на каждое активное событие, отмененные не попадают."""
    regs = sorted(
        (r for r in regs if r.status != RegistrationStatus.CANCELLED),
        key=lambda r: (r.created_at, r.id),
    )
    sheets = [_sheet(ALL_TITLE, regs)]
    used = {ALL_TITLE}
    for event in active_events:
        title = event.title.strip()[:MAX_TITLE] or f"Событие {event.id}"
        if title in used:
            # названия листов в таблице должны быть уникальны
            title = f"{title[: MAX_TITLE - 10]} #{event.id}"
        used.add(title)
        sheets.append(_sheet(title, (r for r in regs if r.event_id == event.id)))
    return sheets


async def collect(session: AsyncSession) -> list[Sheet]:
    return build_sheets(await events.list_active(session), await registrations.list_all(session))
