from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload
from wtforms import (
    BooleanField,
    Form,
    IntegerField,
    SelectField,
    StringField,
    TextAreaField,
    validators,
)

from rodnik.core.models import Account, Child, Submitter
from rodnik.core.services import events
from rodnik.core.services.registrations import RegisterError
from rodnik.core.texts import SUBMITTER_LABELS

REGISTER_ERRORS = {
    RegisterError.EVENT_NOT_FOUND: "Событие не найдено.",
    RegisterError.EVENT_INACTIVE: "Событие выключено, запись на него закрыта.",
    RegisterError.CHILD_NOT_FOUND: "Этот ребенок не из профиля выбранного заявителя.",
    RegisterError.ALREADY_REGISTERED: "Этот участник уже записан на событие.",
    RegisterError.NO_SLOTS: "На событии нет свободных мест.",
    RegisterError.NO_GUARDIAN: "Укажите ответственного взрослого.",
    RegisterError.BAD_PHONE: "Телефон взрослого не похож на российский номер.",
    RegisterError.NO_CONSENT: "Без согласия на обработку данных заявку принять нельзя.",
    RegisterError.BAD_AGE: "Возраст должен быть от 1 до 99.",
    RegisterError.AGE_OUT_OF_RANGE: "Возраст участника вне границ события.",
    RegisterError.BAD_NAME: "ФИО пишется буквами через пробел или дефис.",
}

# «впервые в лагере» бывает не указано, поэтому не галочка
FIRST_TIME_CHOICES = [("", "Не указано"), ("1", "Да"), ("0", "Нет")]


def tri_state(value) -> bool | None:
    if value in (None, "", "None"):
        return None
    return value in (True, "1", "True")


def account_label(account: Account) -> str:
    extra = [f"@{account.username}" if account.username else None, account.phone]
    details = ", ".join(e for e in extra if e)
    return f"{account.full_name} (#{account.id}{', ' + details if details else ''})"


async def _choices(session: AsyncSession):
    event_choices = []
    for event in await events.list_active(session):
        slots = await events.slots_left(session, event)
        free = "без лимита" if slots is None else f"свободно {slots}"
        event_choices.append((event.id, f"{event.title}, {event.date_range} ({free})"))

    accounts = await session.scalars(select(Account).order_by(Account.id))
    account_choices = [(0, "Новый заявитель без мессенджера (записался по телефону)")]
    account_choices += [(a.id, account_label(a)) for a in accounts]

    kids = await session.scalars(
        select(Child).options(selectinload(Child.account)).order_by(Child.last_name)
    )
    child_choices = [(0, "Нет, участник вписан вручную")]
    child_choices += [(c.id, f"{c.full_name} (заявитель: {c.account.full_name})") for c in kids]
    return event_choices, account_choices, child_choices


async def registration_create_form(session_maker: async_sessionmaker) -> type[Form]:
    """Форма ручной записи. Варианты выбора читаются из базы при каждом открытии."""
    async with session_maker() as session:
        event_choices, account_choices, child_choices = await _choices(session)

    optional = [validators.Optional()]
    required = [validators.InputRequired("Обязательное поле")]

    class RegistrationCreateForm(Form):
        event_id = SelectField("Событие", coerce=int, choices=event_choices)
        account_id = SelectField(
            "Заявитель",
            coerce=int,
            choices=account_choices,
            description="Кому уйдут уведомления о статусе. Новый создается без мессенджера.",
        )
        child_id = SelectField(
            "Ребенок из профиля заявителя", coerce=int, choices=child_choices, default=0
        )
        participant_name = StringField(
            "Участник (имя и фамилия)",
            optional,
            description="Если ребенка нет в профиле. Заполните что-то одно.",
        )
        age_at_start = IntegerField("Возраст на начало смены", optional)
        city = StringField("Город", optional)
        first_time = SelectField(
            "Впервые в лагере", choices=FIRST_TIME_CHOICES, coerce=tri_state, default=""
        )
        guardian_name = StringField("ФИО ответственного взрослого", required)
        guardian_phone = StringField("Телефон взрослого", required)
        submitted_by = SelectField(
            "Кто подал",
            choices=[(s.value, SUBMITTER_LABELS[s]) for s in Submitter if s != Submitter.OTHER],
            default=Submitter.GUARDIAN.value,
        )
        consent = BooleanField("Согласие на обработку персональных данных получено")
        comment = TextAreaField("Комментарий заявителя", optional)

    return RegistrationCreateForm
