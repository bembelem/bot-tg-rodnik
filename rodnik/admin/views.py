"""Разделы админки. Изменения с последствиями идут через rodnik.core.services."""

from collections.abc import Collection

from markupsafe import Markup
from sqladmin import ModelView, action
from sqlalchemy import Select, String, cast, delete, or_, select
from sqlalchemy.orm import selectinload
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from wtforms import FileField, Form, SelectField

from rodnik import media
from rodnik.admin.export import participants_csv, yes_no
from rodnik.admin.filters import (
    ChoiceFilter,
    NotByGuardianFilter,
    RelatedFilter,
    UndeliveredFilter,
    YesNoFilter,
)
from rodnik.admin.forms import (
    FIRST_TIME_CHOICES,
    REGISTER_ERRORS,
    registration_create_form,
    tri_state,
)
from rodnik.config import Settings
from rodnik.core.models import (
    ACTIVE_STATUSES,
    Account,
    BotContent,
    Child,
    Delivery,
    Event,
    EventKind,
    Identity,
    Registration,
    RegistrationStatus,
    Submitter,
)
from rodnik.core.services import accounts, events, registrations
from rodnik.core.services.accounts import Recipient
from rodnik.core.services.registrations import Guardian, RegistrationError, normalize_phone
from rodnik.core.texts import EVENT_KINDS, STATUS_LABELS, SUBMITTER_LABELS

DATETIME = "%d.%m.%Y %H:%M"


def _pks(request: Request) -> list[int]:
    raw = request.query_params.get("pks", "")
    return [int(p) for p in raw.split(",") if p.strip().isdigit()]


def _back(request: Request, view: ModelView) -> RedirectResponse:
    """Назад на страницу, с которой вызвано действие, но только внутри админки."""
    referer = request.headers.get("referer", "")
    if referer.startswith(str(request.base_url)):
        return RedirectResponse(referer, status_code=302)
    return RedirectResponse(request.url_for("admin:list", identity=view.identity), 302)


def _datetime(value) -> str:
    return f"{value:{DATETIME}}" if value else ""


def _needs_attention(reg: Registration) -> bool:
    """Подал не родитель, а заявка еще не подтверждена: сначала позвонить взрослому."""
    return reg.submitted_by != Submitter.GUARDIAN and reg.status in (
        RegistrationStatus.PENDING,
        RegistrationStatus.WAITLIST,
    )


def _submitted_by(reg: Registration, _) -> str:
    label = SUBMITTER_LABELS.get(reg.submitted_by, reg.submitted_by)
    if _needs_attention(reg):
        return Markup('<span class="badge bg-red text-white" title="{}">⚠ {}</span>').format(
            "Свяжитесь со взрослым перед подтверждением", label
        )
    return label


_CHANNEL_SHORT = {"telegram": "TG", "max": "MAX"}


def _account_with_ids(account: Account) -> str:
    ids = [
        f"{_CHANNEL_SHORT.get(i.channel, i.channel)} #{i.external_id}"
        for i in account.identities
    ]
    if ids:
        return f"{account.full_name} ({', '.join(ids)})"
    return account.full_name


# встроенная выгрузка SQLAdmin не учитывает фильтры, списки выгружаются действием у события
class RegistrationAdmin(ModelView, model=Registration):
    name = "Участник"
    name_plural = "Участники"
    icon = "fa-solid fa-child"
    can_export = False
    # задает mount из настроек
    admins: Collection[Recipient] = ()

    column_list = [
        Registration.id,
        "event",
        "display_name",
        Registration.age_at_start,
        Registration.first_time,
        Registration.guardian_name,
        Registration.guardian_phone,
        Registration.submitted_by,
        Registration.consent_at,
        Registration.status,
        Registration.paid,
        Registration.created_at,
    ]
    column_details_list = [
        Registration.id,
        "event",
        "account",
        "display_name",
        Registration.age_at_start,
        Registration.first_time,
        Registration.guardian_name,
        Registration.guardian_phone,
        Registration.companion1,
        Registration.companion2,
        Registration.submitted_by,
        Registration.consent_at,
        Registration.status,
        Registration.paid,
        Registration.comment,
        Registration.admin_comment,
        Registration.created_at,
        Registration.updated_at,
    ]
    column_labels = {
        "id": "№",
        "event": "Событие",
        "account": "Заявитель",
        "child": "Ребенок из профиля",
        "display_name": "Участник",
        "participant_name": "Участник (вписан вручную)",
        "age_at_start": "Возраст",
        "first_time": "Впервые",
        "guardian_name": "Ответственный взрослый",
        "guardian_phone": "Телефон",
        "submitted_by": "Кто подал",
        "consent_at": "Согласие",
        "status": "Статус",
        "paid": "Оплачено",
        "comment": "Комментарий заявителя",
        "admin_comment": "Комментарий админа",
        "companion1": "Едет с ребенком: родитель 1",
        "companion2": "Едет с ребенком: родитель 2",
        "created_at": "Дата заявки",
        "updated_at": "Изменено",
    }
    column_formatters = {
        "event": lambda m, _: m.event.title,
        "first_time": lambda m, _: yes_no(m.first_time),
        "submitted_by": _submitted_by,
        "consent_at": lambda m, _: "есть" if m.consent_at else "нет",
        "status": lambda m, _: STATUS_LABELS.get(m.status, m.status),
        "paid": lambda m, _: yes_no(m.paid),
        "created_at": lambda m, _: _datetime(m.created_at),
    }
    column_formatters_detail = {
        **column_formatters,
        "account": lambda m, _: _account_with_ids(m.account),
        "consent_at": lambda m, _: _datetime(m.consent_at) or "нет",
        "updated_at": lambda m, _: _datetime(m.updated_at),
    }
    column_searchable_list = [Registration.guardian_name]
    column_sortable_list = [
        Registration.id,
        Registration.created_at,
        Registration.status,
        Registration.age_at_start,
    ]
    column_default_sort = [("created_at", True)]
    column_filters = [
        RelatedFilter(Registration.event_id, Event.title, title="Событие"),
        ChoiceFilter(
            Registration.status,
            [(s.value, STATUS_LABELS[s]) for s in RegistrationStatus],
            title="Статус",
        ),
        YesNoFilter(Registration.paid, title="Оплачено"),
        NotByGuardianFilter(),
    ]

    # статус, событие, заявитель, consent_at и submitted_by в форме не меняются
    form_columns = [
        Registration.participant_name,
        Registration.age_at_start,
        Registration.first_time,
        Registration.guardian_name,
        Registration.guardian_phone,
        Registration.companion1,
        Registration.companion2,
        Registration.paid,
        Registration.comment,
        Registration.admin_comment,
    ]
    # отличает форму создания от формы правки в scaffold_form
    form_create_rules = ["event_id", "account_id", "child_id", "participant_name"]
    form_overrides = {"first_time": SelectField}
    form_args = {
        "first_time": {"choices": FIRST_TIME_CHOICES, "coerce": tri_state},
        "participant_name": {
            "description": "Только для участника не из профиля. Имя ребенка правится в «Дети»."
        },
        "guardian_phone": {"description": "Сохранится в виде +7XXXXXXXXXX"},
    }

    def search_placeholder(self) -> str:
        return "Имя участника, взрослого или телефон"

    def search_query(self, stmt: Select, term: str) -> Select:
        term = term.strip()
        like = f"%{term}%"
        conditions = [
            Registration.participant_name.ilike(like),
            Registration.guardian_name.ilike(like),
            Child.first_name.ilike(like),
            Child.last_name.ilike(like),
            (Child.first_name + " " + Child.last_name).ilike(like),
            Registration.guardian_phone.ilike(like),
        ]
        digits = "".join(c for c in term if c.isdigit())
        if len(digits) >= 3:
            phone = cast(Registration.guardian_phone, String)
            conditions.append(phone.contains(digits))
            # телефоны хранятся как +7..., а ищут часто с 8
            if digits[0] == "8":
                conditions.append(phone.contains("7" + digits[1:]))
        return stmt.outerjoin(Child, Registration.child_id == Child.id).where(or_(*conditions))

    def list_query(self, request: Request) -> Select:
        return select(Registration).options(
            selectinload(Registration.event),
            selectinload(Registration.child),
            selectinload(Registration.account),
        )

    def details_query(self, request: Request) -> Select:
        return (
            select(Registration)
            .options(
                selectinload(Registration.event),
                selectinload(Registration.child),
                selectinload(Registration.account).selectinload(Account.identities),
            )
            .where(Registration.id == int(request.path_params["pk"]))
        )

    def hidden_detail_fields(self, model: Registration) -> set[str]:
        """Скрываем только поля, которых не может быть у данного типа события."""
        if not model.event.is_shift:
            return {"age_at_start", "first_time", "companion1", "companion2", "submitted_by"}
        if not model.event.with_parents:
            return {"companion1", "companion2"}
        return set()

    async def scaffold_form(self, rules: list[str] | None = None) -> type[Form]:
        if rules is self._form_create_rules:
            return await registration_create_form(self.session_maker)
        return await super().scaffold_form(rules)

    async def insert_model(self, request: Request, data: dict) -> Registration:
        """Ручная запись: те же проверки, что в боте. Ошибку SQLAdmin покажет над формой."""
        child_id = data["child_id"] or None
        participant_name = (data.get("participant_name") or "").strip() or None
        if (child_id is None) == (participant_name is None):
            raise ValueError("Выберите ребенка из профиля или впишите имя участника, что-то одно.")

        async with self.session_maker() as session:
            account_id = data["account_id"]
            if not account_id:
                account = await accounts.create_offline(
                    session,
                    first_name=data["guardian_name"],
                    phone=normalize_phone(data["guardian_phone"]),
                )
                account_id = account.id
            try:
                reg = await registrations.register(
                    session,
                    account_id,
                    data["event_id"],
                    guardian=Guardian(data["guardian_name"], data["guardian_phone"]),
                    submitted_by=Submitter(data["submitted_by"]),
                    consent=data["consent"],
                    child_id=child_id,
                    participant_name=participant_name,
                    age_at_start=data.get("age_at_start"),
                    first_time=data.get("first_time"),
                    comment=data.get("comment") or None,
                    admins=self.admins,
                )
            except RegistrationError as e:
                raise ValueError(REGISTER_ERRORS[e.reason]) from e
            await session.commit()
            return reg

    async def on_model_change(self, data: dict, model, is_created: bool, request: Request) -> None:
        for field in (
            "participant_name",
            "comment",
            "admin_comment",
            "companion1",
            "companion2",
        ):
            if field in data:
                data[field] = (data[field] or "").strip() or None
        if "guardian_phone" in data:
            phone = normalize_phone(data["guardian_phone"] or "")
            if phone is None:
                raise ValueError("Телефон взрослого не похож на российский номер.")
            data["guardian_phone"] = phone
        if not (data.get("guardian_name") or "").strip():
            raise ValueError("Укажите ответственного взрослого.")

    async def delete_model(self, request: Request, pk) -> None:
        async with self.session_maker() as session:
            await registrations.delete(session, int(pk))
            await session.commit()

    async def _set_status(self, request: Request, status: RegistrationStatus) -> Response:
        async with self.session_maker() as session:
            for pk in _pks(request):
                await registrations.set_status(session, pk, status)
            await session.commit()
        return _back(request, self)

    @action(
        "confirm",
        "Подтвердить",
        "Подтвердить выбранные записи? Заявителям уйдет уведомление.",
    )
    async def confirm(self, request: Request) -> Response:
        return await self._set_status(request, RegistrationStatus.CONFIRMED)

    @action(
        "waitlist",
        "Лист ожидания",
        "Перевести выбранные записи в лист ожидания? Заявителям уйдет уведомление.",
    )
    async def waitlist(self, request: Request) -> Response:
        return await self._set_status(request, RegistrationStatus.WAITLIST)

    @action(
        "cancel",
        "Отменить",
        "Отменить выбранные записи? Заявителям уйдет уведомление.",
    )
    async def cancel(self, request: Request) -> Response:
        return await self._set_status(request, RegistrationStatus.CANCELLED)


def _places(event: Event, _) -> str:
    taken = sum(r.seats for r in event.registrations if r.status in ACTIVE_STATUSES)
    if event.max_participants is None:
        text = f"занято {taken}, без лимита"
    else:
        text = f"занято {taken} из {event.max_participants}, свободно "
        text += str(max(0, event.max_participants - taken))
    # ведет к списку участников с фильтром по этому событию
    return Markup('<a href="{}">{}</a>').format(
        f"/admin/registration/list?event_id={event.id}", text
    )


PRESETS = media.preset_urls()


def _preset_gallery() -> Markup:
    """Превью картинок набора с номерами под полем выбора."""
    items = Markup("").join(
        Markup(
            '<figure style="display:inline-block;margin:4px;text-align:center">'
            '<img src="{}" style="width:120px;border-radius:8px;display:block">'
            "<figcaption>{}</figcaption></figure>"
        ).format(url, i)
        for i, url in enumerate(PRESETS, 1)
    )
    return Markup("Если не выбрать, достанется свободная картинка из набора.<br>") + items


def _thumb(event: Event, _) -> Markup | str:
    if not event.image:
        return "авто"
    return Markup('<img src="{}" style="height:48px;border-radius:6px">').format(event.image)


class EventAdmin(ModelView, model=Event):
    name = "Смена или мероприятие"
    name_plural = "Смены и мероприятия"
    icon = "fa-solid fa-campground"
    can_export = False

    column_list = [
        Event.id,
        Event.kind,
        Event.title,
        Event.start_date,
        Event.end_date,
        Event.price,
        Event.max_participants,
        Event.age_min,
        Event.is_active,
        Event.image,
    ]
    column_details_list = [
        Event.id,
        Event.kind,
        Event.with_parents,
        Event.title,
        Event.description,
        Event.start_date,
        Event.end_date,
        Event.price,
        Event.max_participants,
        Event.age_min,
        Event.age_max,
        Event.is_active,
        Event.image,
        Event.created_at,
    ]
    column_labels = {
        "id": "№",
        "kind": "Тип",
        "with_parents": "Можно с родителями",
        "title": "Название",
        "description": "Описание",
        "start_date": "Начало",
        "end_date": "Конец",
        "price": "Цена, руб.",
        "max_participants": "Места",
        "age_min": "Возраст от",
        "age_max": "Возраст до",
        "is_active": "Запись открыта",
        "image": "Картинка",
        "created_at": "Создано",
    }
    column_formatters = {
        "kind": lambda m, _: EVENT_KINDS.get(m.kind, m.kind),
        "image": _thumb,
        "max_participants": _places,
        "age_min": lambda m, _: m.age_range,
        "is_active": lambda m, _: yes_no(m.is_active),
        "start_date": lambda m, _: f"{m.start_date:%d.%m.%Y}" if m.start_date else "",
        "end_date": lambda m, _: f"{m.end_date:%d.%m.%Y}" if m.end_date else "",
    }
    column_formatters_detail = {
        **column_formatters,
        "with_parents": lambda m, _: yes_no(m.with_parents),
        "age_min": lambda m, _: m.age_min,
        "created_at": lambda m, _: _datetime(m.created_at),
    }
    column_searchable_list = [Event.title]
    column_sortable_list = [Event.id, Event.title, Event.start_date, Event.is_active]
    column_default_sort = [("start_date", True)]
    column_filters = [YesNoFilter(Event.is_active, title="Запись открыта")]

    form_columns = [
        Event.kind,
        Event.with_parents,
        Event.title,
        Event.description,
        Event.start_date,
        Event.end_date,
        Event.price,
        Event.max_participants,
        Event.age_min,
        Event.age_max,
        Event.is_active,
        Event.image,
    ]
    form_overrides = {"kind": SelectField, "image": SelectField}
    form_args = {
        "kind": {
            "label": "Тип",
            "choices": [(k.value, EVENT_KINDS[k]) for k in EventKind],
            "description": "Смена: ребенок и родитель. Мероприятие: только ФИО и телефон.",
        },
        "max_participants": {"label": "Лимит мест", "description": "Пусто: без ограничений"},
        "with_parents": {
            "label": "Можно с родителями",
        },
        "image": {
            "label": "Картинка из набора",
            "choices": [("", "Автоматически")]
            + [(url, f"Картинка {i}") for i, url in enumerate(PRESETS, 1)],
            # загруженная картинка не входит в список, но остается выбранной
            "validate_choice": False,
            "description": _preset_gallery(),
        },
    }
    # задается в mount: нужна папка для загрузок
    settings: Settings | None = None

    async def scaffold_form(self, rules: list[str] | None = None) -> type[Form]:
        form = await super().scaffold_form(rules)

        class EventForm(form):
            image_file = FileField(
                "Или своя картинка",
                description="JPG, PNG или WebP до 5 МБ, лучше горизонтальная. Заменит выбор выше.",
            )

        return EventForm

    async def on_model_change(self, data: dict, model, is_created: bool, request: Request) -> None:
        upload = data.pop("image_file", None)
        if upload is not None and getattr(upload, "filename", ""):
            data["image"] = media.save_upload(self.settings, upload.filename, await upload.read())
        elif not data.get("image"):
            data["image"] = None

    def list_query(self, request: Request) -> Select:
        return select(Event).options(selectinload(Event.registrations))

    def details_query(self, request: Request) -> Select:
        return self.list_query(request).where(Event.id == int(request.path_params["pk"]))

    async def delete_model(self, request: Request, pk) -> None:
        async with self.session_maker() as session:
            await events.delete(session, int(pk))
            await session.commit()

    async def _set_active(self, request: Request, is_active: bool) -> Response:
        async with self.session_maker() as session:
            for pk in _pks(request):
                await events.set_active(session, pk, is_active)
            await session.commit()
        return _back(request, self)

    @action("enable", "Открыть запись")
    async def enable(self, request: Request) -> Response:
        return await self._set_active(request, True)

    @action("disable", "Закрыть запись", "Закрыть запись на выбранные события?")
    async def disable(self, request: Request) -> Response:
        return await self._set_active(request, False)

    @action("export-csv", "Выгрузить участников в CSV")
    async def export_csv(self, request: Request) -> Response:
        pks = _pks(request)
        async with self.session_maker() as session:
            regs = [r for pk in pks for r in await registrations.list_for_event(session, pk)]
        name = f"participants-{pks[0]}.csv" if len(pks) == 1 else "participants.csv"
        return Response(
            participants_csv(regs),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )


class AccountAdmin(ModelView, model=Account):
    name = "Заявитель"
    name_plural = "Заявители"
    icon = "fa-solid fa-user"
    can_export = False
    can_create = False
    can_delete = False

    column_list = [
        Account.id,
        Account.first_name,
        Account.last_name,
        Account.username,
        Account.phone,
        "identities",
        Account.created_at,
    ]
    column_details_list = [
        Account.id,
        Account.first_name,
        Account.last_name,
        Account.username,
        Account.phone,
        "identities",
        "children",
        "registrations",
        Account.created_at,
    ]
    column_labels = {
        "id": "№",
        "first_name": "Имя",
        "last_name": "Фамилия",
        "username": "Username",
        "phone": "Телефон",
        "identities": "Мессенджеры",
        "children": "Дети",
        "registrations": "Заявки",
        "created_at": "Первый вход",
    }
    column_formatters = {
        "identities": lambda m, _: [f"{i.channel}: {i.external_id}" for i in m.identities],
        "created_at": lambda m, _: _datetime(m.created_at),
    }
    column_formatters_detail = {
        **column_formatters,
        "children": lambda m, _: [c.full_name for c in m.children],
        "registrations": lambda m, _: [
            f"{r.event.title}: {r.display_name}, {STATUS_LABELS.get(r.status, r.status)}"
            for r in m.registrations
        ],
    }
    column_searchable_list = [
        Account.first_name,
        Account.last_name,
        Account.username,
        Account.phone,
    ]
    column_sortable_list = [Account.id, Account.created_at]
    column_default_sort = [("id", True)]
    form_columns = [Account.first_name, Account.last_name, Account.username, Account.phone]

    def list_query(self, request: Request) -> Select:
        return select(Account).options(selectinload(Account.identities))

    def details_query(self, request: Request) -> Select:
        return (
            select(Account)
            .options(
                selectinload(Account.identities),
                selectinload(Account.children),
                selectinload(Account.registrations).selectinload(Registration.event),
                selectinload(Account.registrations).selectinload(Registration.child),
            )
            .where(Account.id == int(request.path_params["pk"]))
        )


class IdentityAdmin(ModelView, model=Identity):
    """Привязанный мессенджер. Только просмотр, в меню не показывается."""

    name = "Мессенджер"
    name_plural = "Мессенджеры"
    can_export = False
    can_create = False
    can_edit = False
    can_delete = False
    column_list = [Identity.id, Identity.channel, Identity.external_id, "account"]
    column_labels = {
        "id": "№",
        "channel": "Мессенджер",
        "external_id": "id в мессенджере",
        "account": "Заявитель",
    }
    column_formatters = {"account": lambda m, _: m.account.full_name}

    def is_visible(self, request: Request) -> bool:
        return False


class BotContentAdmin(ModelView, model=BotContent):
    """Тексты, которые показываются пользователям в Telegram и MAX."""

    name = "Раздел"
    name_plural = "О лагере"
    icon = "fa-solid fa-pen-to-square"
    can_export = False
    can_create = False
    can_delete = False

    column_list = [BotContent.label, BotContent.key, BotContent.updated_at]
    column_details_list = [
        BotContent.label,
        BotContent.key,
        BotContent.value,
        BotContent.updated_at,
    ]
    column_labels = {
        "label": "Раздел",
        "key": "Ключ",
        "value": "Текст ответа",
        "updated_at": "Изменено",
    }
    column_formatters = {"updated_at": lambda m, _: _datetime(m.updated_at)}
    column_formatters_detail = column_formatters
    column_sortable_list = [BotContent.id, BotContent.label, BotContent.updated_at]
    column_default_sort = [("id", False)]
    form_columns = [BotContent.label, BotContent.value]
    form_args = {
        "label": {
            "label": "Название раздела",
            "description": "Короткое название карточки в админке, например: Стоимость.",
        },
        "value": {
            "label": "Текст ответа",
            "description": "Изменения сразу используются обоими ботами после сохранения.",
        },
    }
    column_formatters = {"updated_at": lambda m, _: _datetime(m.updated_at)}

    async def on_model_change(self, data: dict, model, is_created: bool, request: Request) -> None:
        if not (data.get("label") or "").strip():
            raise ValueError("Укажите название раздела.")
        if not (data.get("value") or "").strip():
            raise ValueError("Текст ответа не может быть пустым.")
        data["label"] = data["label"].strip()
        data["value"] = data["value"].strip()


class DeliveryAdmin(ModelView, model=Delivery):
    name = "Уведомление"
    name_plural = "Очередь уведомлений"
    icon = "fa-solid fa-paper-plane"
    can_export = False
    can_create = False
    can_edit = False
    can_delete = False

    column_list = [
        Delivery.id,
        Delivery.created_at,
        Delivery.channel,
        Delivery.external_id,
        Delivery.text,
        Delivery.attempts,
        Delivery.sent_at,
        Delivery.last_error,
    ]
    column_details_list = column_list
    column_labels = {
        "id": "№",
        "created_at": "Создано",
        "channel": "Мессенджер",
        "external_id": "Получатель",
        "text": "Текст",
        "attempts": "Попыток",
        "sent_at": "Отправлено",
        "last_error": "Ошибка",
    }
    column_formatters = {
        "created_at": lambda m, _: _datetime(m.created_at),
        "sent_at": lambda m, _: _datetime(m.sent_at) or "нет",
        "text": lambda m, _: m.text if len(m.text) <= 80 else m.text[:80] + "…",
    }
    column_formatters_detail = {**column_formatters, "text": lambda m, _: m.text}
    column_sortable_list = [Delivery.id, Delivery.attempts, Delivery.sent_at]
    column_default_sort = [("id", True)]
    column_filters = [
        UndeliveredFilter(),
        ChoiceFilter(
            Delivery.channel, [("telegram", "Telegram"), ("max", "MAX")], title="Мессенджер"
        ),
    ]

    @action(
        "delete-selected",
        "Удалить выбранные",
        "Удалить выбранные уведомления?",
    )
    async def delete_selected(self, request: Request) -> Response:
        pks = _pks(request)
        async with self.session_maker() as session:
            if pks:
                await session.execute(delete(Delivery).where(Delivery.id.in_(pks)))
            await session.commit()
        return _back(request, self)
