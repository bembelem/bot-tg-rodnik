"""Общие тексты уведомлений. Простой текст без разметки: его получают и Telegram, и MAX."""

from rodnik.core.models import Event, EventKind, Registration, RegistrationStatus, Submitter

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


EVENT_KINDS = {
    EventKind.SHIFT: "Смена",
    EventKind.EVENT: "Мероприятие",
}


def new_registration(event: Event, participant: str, reg: Registration) -> str:
    head = (
        f"📝 Новая заявка!\n\n{EVENT_KINDS[event.kind]}: {event.title}\nУчастник: {participant}\n"
    )
    status = f"Статус: {STATUS_LABELS[RegistrationStatus.PENDING]}"
    if not event.is_shift:
        return head + f"Телефон: {reg.guardian_phone}\n" + status
    text = (
        head + f"Родитель: {reg.guardian_name}, {reg.guardian_phone}\n"
        f"Подал: {SUBMITTER_LABELS.get(reg.submitted_by, reg.submitted_by)}\n"
        + (f"Едут с ребенком: {', '.join(reg.companions)}\n" if reg.companions else "")
        + status
    )
    if reg.submitted_by != Submitter.GUARDIAN:
        text += "\n\n⚠️ Заявку подал не родитель. Свяжитесь со взрослым перед подтверждением."
    return text


def age_out_of_range(event: Event) -> str:
    return f"«{event.title}» для участников {event.age_range}. С этим возрастом записаться нельзя."


NAME_HINT = "Напишите фамилию и имя буквами, например: Иванова Анна."


CHANNEL_LABELS = {
    "telegram": "Telegram",
    "max": "MAX",
}


# Ошибки заявки, общие для бота, MAX и WebApp. Ключи: RegisterError.
REGISTER_ERRORS = {
    "event_not_found": "Такое событие не найдено.",
    "event_inactive": "Запись на это событие закрыта.",
    "child_not_found": "Ребенок не найден в вашем профиле.",
    "already_registered": "Этот участник уже записан на это событие.",
    "no_slots": "К сожалению, свободных мест не осталось.",
    "no_guardian": "Укажите ФИО ответственного взрослого.",
    "bad_phone": "Телефон не похож на российский номер. Пример: +7 900 123-45-67.",
    "no_consent": "Без согласия на обработку персональных данных заявку принять нельзя.",
    "bad_age": "Возраст укажите числом от 1 до 99.",
    "age_out_of_range": "Возраст участника не подходит для этой смены.",
    "bad_name": "ФИО пишется буквами через пробел или дефис. Пример: Иванова Анна Сергеевна.",
}


# Справка о лагере. Факты из docs/camp-info.md, при изменении правятся вместе.

ABOUT = (
    "🏕 Эколагерь «Родник»\n\n"
    "Я Лесовичок, символ эколагеря «Родник» и талисман бота. "
    "Отвечу на частые вопросы и помогу записаться на смену.\n\n"
    "Выберите вопрос ниже."
)

SHIFTS = (
    "📅 Смены 2026\n\n"
    "1 смена: 01.07 – 15.07, 15 дней\n"
    "2 смена: 19.07 – 02.08, 15 дней\n"
    "3 смена: 08.08 – 14.08, 7 дней, дети с родителями и без"
)

PRICES = (
    "💰 Стоимость 2026\n\n"
    "1 и 2 смены: 35 000 ₽\n"
    "3 смена: 15 000 ₽\n\n"
    "Скидки:\n"
    "• второй ребенок из одной семьи: минус 5 000 ₽;\n"
    "• оплата двух смен: минус 5 000 ₽ (за каждого ребенка, если их двое);\n"
    "• оплата до 31 марта: 30 000 ₽ вместо 35 000 ₽, остальные скидки тоже действуют;\n"
    "• можно платить частями до 10 июня."
)

INCLUDED = (
    "Лесовичок живет в лесу как дома 🏡, но и ему приходится просить Зайку починить "
    "одежку за то, что следы ее спрячет от охотников 🦊. А «родниковцам» так не получится)\n\n"
    "🎒 Что входит в стоимость\n\n"
    "• автобус туда и обратно;\n"
    "• 4-разовое питание, готовят на костре;\n"
    "• проживание в 3-4-местных палатках;\n"
    "• эколого-воспитательная программа 24/7;\n"
    "• аренда участка;\n"
    "• подготовка лагеря: ремонт палаток, горячая вода в душе, туалеты, обработка от клещей, "
    "медосмотр, лекарства, хозяйственные вещи, призы, именные футболки."
)

HOW_TO_JOIN = (
    "✍️ Как записаться\n\n"
    "1. Заполните заявку в боте: выберите смену в «Ближайших событиях» и ответьте на вопросы.\n"
    "2. Новички: собеседование с ребенком, оформление только после него. "
    "В мае подготовительные выходы: костер, приготовление еды и другое.\n"
    "3. Уже были в лагере: анкета и заявление, сканы на rodniknew@mail.ru, взнос "
    "(проверьте назначение платежа), затем «Путеводитель участника».\n"
    "4. Бланки анкеты и заявления на сайте лагеря."
)

CONTACTS = (
    "📞 Есть вопросы?\n\n"
    "Директор, «главный вождь»: Александра Зацаринная\n"
    "+7 962 581-87-13, можно в Telegram или звонком.\n"
    "Почта: rodniknew@mail.ru"
)

_NEXT_STEPS_NEW = (
    "Что дальше: администратор позвонит ответственному взрослому и пригласит на "
    "собеседование с участником. Оформление только после него. В мае будут "
    "подготовительные выходы."
)

_NEXT_STEPS_RETURNING = (
    "Что дальше: заполните анкету и заявление (бланки на сайте лагеря), пришлите сканы "
    "на rodniknew@mail.ru и оплатите взнос, проверив назначение платежа. "
    "После этого пришлем «Путеводитель участника»."
)


def next_steps(first_time: bool | None) -> str:
    """Что делать после заявки: новичкам собеседование, бывалым анкета и взнос."""
    return _NEXT_STEPS_RETURNING if first_time is False else _NEXT_STEPS_NEW


# Привязка второго мессенджера


def link_code(code: str, minutes: int) -> str:
    return (
        "🔗 Привязка другого мессенджера\n\n"
        f"Отправьте боту «Родника» в другом мессенджере команду:\n/link {code}\n\n"
        f"Код действует {minutes} минут. После привязки уведомления будут приходить в оба."
    )


LINK_RESULTS = {
    "linked": "✅ Мессенджер привязан. Дети и записи теперь общие, уведомления придут в оба.",
    "already_linked": "Этот мессенджер уже привязан к вашему профилю.",
    "invalid": "❌ Код не подошел. Получите новый в профиле в другом мессенджере.",
}

LINK_USAGE = "Отправьте команду с кодом из профиля в другом мессенджере, например: /link A1B2C3"
