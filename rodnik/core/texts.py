"""Общие тексты уведомлений. Простой текст без разметки: его получают и Telegram, и MAX."""

from rodnik.core.models import Event, Registration, RegistrationStatus, Submitter

STATUS_LABELS = {
    RegistrationStatus.PENDING: "⏳ Ожидает подтверждения",
    RegistrationStatus.CONFIRMED: "✅ Подтверждена",
    RegistrationStatus.WAITLIST: "🕐 Лист ожидания",
    RegistrationStatus.CANCELLED: "❌ Отменена",
}

STATUS_ICONS = {
    RegistrationStatus.PENDING: "⏳",
    RegistrationStatus.CONFIRMED: "✅",
    RegistrationStatus.WAITLIST: "🕐",
    RegistrationStatus.CANCELLED: "❌",
}

_STATUS_CHANGED = {
    RegistrationStatus.CONFIRMED: "✅ Ваша запись подтверждена!",
    RegistrationStatus.WAITLIST: "🕐 Вы переведены в лист ожидания.",
    RegistrationStatus.CANCELLED: "❌ Ваша запись отменена.",
}


def status_changed(reg: Registration) -> str:
    head = _STATUS_CHANGED.get(reg.status, "Статус записи изменен.")
    return f"{head}\n\nСобытие: {reg.event.title}\nУчастник: {reg.display_name}"


SUBMITTER_LABELS = {
    Submitter.GUARDIAN: "родитель",
    Submitter.PARTICIPANT: "сам участник",
    Submitter.OTHER: "другой человек",
}


def new_registration(event: Event, participant: str, reg: Registration) -> str:
    text = (
        "📝 Новая заявка!\n\n"
        f"Событие: {event.title}\n"
        f"Участник: {participant}\n"
        f"Ответственный взрослый: {reg.guardian_name}, {reg.guardian_phone}\n"
        f"Подал: {SUBMITTER_LABELS.get(reg.submitted_by, reg.submitted_by)}\n"
        f"Статус: {STATUS_LABELS[RegistrationStatus.PENDING]}"
    )
    if reg.submitted_by != Submitter.GUARDIAN:
        text += "\n\n⚠️ Заявку подал не родитель. Свяжитесь со взрослым перед подтверждением."
    return text
