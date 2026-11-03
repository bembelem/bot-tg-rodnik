"""Общие тексты уведомлений. Простой текст без разметки: его получают и Telegram, и MAX."""

from rodnik.core.models import Event, Registration, RegistrationStatus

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


def new_registration(event: Event, participant: str, parent_name: str) -> str:
    return (
        "📝 Новая запись!\n\n"
        f"Событие: {event.title}\n"
        f"Участник: {participant}\n"
        f"Родитель: {parent_name}\n"
        f"Статус: {STATUS_LABELS[RegistrationStatus.PENDING]}"
    )
