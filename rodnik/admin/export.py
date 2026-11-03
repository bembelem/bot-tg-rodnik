"""Выгрузка участников события: для автобуса, медосмотра, списков на смену."""

import csv
import io
from collections.abc import Iterable

from rodnik.core.models import Registration
from rodnik.core.texts import STATUS_LABELS, SUBMITTER_LABELS

HEADER = [
    "Событие",
    "Участник",
    "Возраст",
    "Город",
    "Впервые",
    "Ответственный взрослый",
    "Телефон",
    "Кто подал",
    "Согласие",
    "Статус",
    "Оплачено",
    "Комментарий",
    "Комментарий админа",
    "Дата заявки",
]


def yes_no(value: bool | None) -> str:
    return "" if value is None else ("да" if value else "нет")


def participants_csv(regs: Iterable[Registration]) -> str:
    """CSV через точку с запятой и с BOM: так его без настройки открывает Excel."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(HEADER)
    for r in regs:
        writer.writerow(
            [
                r.event.title,
                r.display_name,
                r.age_at_start or "",
                r.city or "",
                yes_no(r.first_time),
                r.guardian_name,
                r.guardian_phone,
                SUBMITTER_LABELS.get(r.submitted_by, r.submitted_by),
                yes_no(r.consent_at is not None),
                STATUS_LABELS.get(r.status, r.status),
                yes_no(r.paid),
                r.comment or "",
                r.admin_comment or "",
                f"{r.created_at:%d.%m.%Y %H:%M}" if r.created_at else "",
            ]
        )
    return "﻿" + buf.getvalue()
