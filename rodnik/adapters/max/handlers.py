"""Экраны и пошаговые сценарии MAX. Данные меняются только через rodnik.core.services."""

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.adapters.max import stickers, texts
from rodnik.adapters.max.keyboards import Rows, Screen, back, button, home_button, link
from rodnik.adapters.max.updates import Incoming, Kind
from rodnik.core import texts as core_texts
from rodnik.core.models import Account, Channel, Event, EventKind, RegistrationStatus, Submitter
from rodnik.core.services import accounts, content, events, linking, notifications, registrations
from rodnik.core.services.accounts import Recipient
from rodnik.core.services.linking import LinkResult
from rodnik.core.services.registrations import (
    Guardian,
    RegisterError,
    RegistrationError,
    full_name,
)

CHANNEL_LABELS = {Channel.TELEGRAM: "Telegram", Channel.MAX: "MAX"}
SKIP = {"—", "-", "–"}
# кнопки списков: 30 рядов в клавиатуре минус служебные
LIST_LIMIT = 25


@dataclass
class Form:
    """Пошаговый ввод: текущий шаг и собранные данные."""

    step: str
    data: dict = field(default_factory=dict)


@dataclass
class Ctx:
    session: AsyncSession
    account: Account
    inc: Incoming
    created: bool
    admins: Collection[Recipient]
    webapp_url: str
    admin_url: str = ""

    async def is_admin(self) -> bool:
        return await accounts.is_admin(self.session, self.account.id, self.admins)


def _int(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None


def _parse_date(value: str) -> date | None:
    return datetime.strptime(value.strip(), "%d.%m.%Y").date()


def _price(price: int) -> str:
    return f"{price:,} ₽".replace(",", " ") if price else "Бесплатно"


def _kind(event: Event) -> str:
    return core_texts.EVENT_KINDS.get(event.kind, "Событие")


def _parents_mark(event: Event) -> str:
    return f" ({texts.WITH_PARENTS})" if event.with_parents else ""


def _going_with_child(d: dict) -> list[str]:
    """На семейной смене едет родитель из контакта и второй, если указан."""
    if not d.get("with_parents"):
        return []
    return [d["guardian_name"], *d.get("companions", [])]


def _companions_line(names: list[str]) -> str:
    return f"Едут с ребенком: {', '.join(names)}\n" if names else ""


class Handlers:
    """Логика бота без сети: на вход Incoming, на выход экран."""

    # callback-кнопки внутри пошагового ввода; остальные кнопки сбрасывают ввод
    FORM_BUTTONS = {
        *("who", "regkid", "ft", "alone", "cok", "cedit", "consent"),
        *("adm_evok", "adm_bcok"),
    }

    def __init__(self) -> None:
        self.forms: dict[int, Form] = {}

    async def handle(self, ctx: Ctx) -> Screen:
        if ctx.inc.kind == Kind.START:
            return await self.start(ctx)
        if ctx.inc.kind == Kind.CALLBACK:
            return await self.on_callback(ctx)
        return await self.on_text(ctx)

    # ---------- текст ----------

    async def on_text(self, ctx: Ctx) -> Screen:
        text = ctx.inc.text
        if text.split(maxsplit=1)[:1] == ["/start"]:
            return await self.start(ctx)
        form = self.forms.get(ctx.inc.user.user_id)
        if form is None:
            return await self.home(ctx, texts.UNKNOWN)
        step = getattr(self, f"input_{form.step}", None)
        if step is None:
            return Screen("Выберите вариант кнопкой ниже.", [home_button()])
        return await step(ctx, form, text)

    async def link(self, session: AsyncSession, inc: Incoming) -> Screen:
        """/link КОД. До get_or_create: в MAX заявителя может еще не быть."""
        parts = inc.text.split()
        if len(parts) != 2:
            return Screen(texts.LINK_USAGE)
        result = await linking.redeem_code(session, parts[1], Channel.MAX, str(inc.user.user_id))
        text = {
            LinkResult.LINKED: texts.LINK_OK,
            LinkResult.ALREADY_LINKED: texts.LINK_ALREADY,
        }.get(result, texts.LINK_INVALID)
        return Screen(text, [home_button()] if result != LinkResult.INVALID else [])

    async def start(self, ctx: Ctx) -> Screen:
        self.forms.pop(ctx.inc.user.user_id, None)
        return await self.home(
            ctx,
            texts.WELCOME_NEW if ctx.created else texts.WELCOME_BACK,
            stickers.WELCOME if ctx.created else None,
        )

    async def home(
        self, ctx: Ctx, head: str = texts.MENU, sticker_code: str | None = None
    ) -> Screen:
        rows: Rows = []
        if ctx.webapp_url:
            rows.append([link("📝 Записаться на смену", ctx.webapp_url)])
        rows.extend([
            [button("📅 Ближайшие события", "events")],
            [button("📋 Мои записи", "regs"), button("👤 Мой профиль", "profile")],
            [button("🌲 О лагере", "about")],
        ])
        if await ctx.is_admin():
            rows.append([button("⚙️ Панель управления", "adm")])
        return Screen(head, rows, sticker_code)

    # ---------- кнопки ----------

    async def on_callback(self, ctx: Ctx) -> Screen:
        name, *args = ctx.inc.payload.split(":")
        if name == "adm":
            if not await ctx.is_admin():
                self.forms.pop(ctx.inc.user.user_id, None)
                return await self.home(ctx, "Нет доступа.")
            name, args = (f"adm_{args[0]}", args[1:]) if args else ("adm_menu", [])
        if name not in self.FORM_BUTTONS:
            self.forms.pop(ctx.inc.user.user_id, None)
        handler = getattr(self, f"cb_{name}", None)
        if handler is None:
            return await self.home(ctx, texts.UNKNOWN)
        try:
            return await handler(ctx, *args)
        except (TypeError, ValueError):
            # payload не нашего формата: лишние аргументы или не число вместо id
            return await self.home(ctx, texts.UNKNOWN)

    async def cb_home(self, ctx: Ctx) -> Screen:
        return await self.home(ctx)

    # ---------- о лагере ----------

    async def cb_about(self, ctx: Ctx) -> Screen:
        return Screen(
            await content.get(ctx.session, "about"),
            [
                [button("📅 Когда смены?", "faq:dates")],
                [button("💰 Сколько стоит?", "faq:price")],
                [button("🎒 Что входит в стоимость?", "faq:included")],
                [button("📞 Есть вопросы", "faq:contacts")],
                home_button(),
            ],
        )

    async def cb_faq(self, ctx: Ctx, topic: str = "") -> Screen:
        keys = {
            "dates": "shifts",
            "price": "prices",
            "included": "included",
            "contacts": "contacts",
        }
        text = await content.get(ctx.session, keys[topic]) if topic in keys else None
        if text is None:
            return await self.cb_about(ctx)
        return Screen(text, [[button("📅 Записаться", "events")], back("about"), home_button()])

    # ---------- профиль и привязка ----------

    async def cb_profile(self, ctx: Ctx) -> Screen:
        acc = ctx.account
        linked = await accounts.identities_of(ctx.session, acc.id)
        channels = ", ".join(sorted(CHANNEL_LABELS.get(i.channel, i.channel) for i in linked))
        text = (
            "👤 Профиль\n\n"
            f"Имя: {acc.full_name}\n"
            f"Username: {'@' + acc.username if acc.username else 'не указан'}\n"
            f"Телефон: {acc.phone or 'не указан'}\n"
            f"Мессенджеры: {channels}"
        )
        return Screen(text, [[button("🔗 Привязать другой мессенджер", "linkcode")], home_button()])

    async def cb_linkcode(self, ctx: Ctx) -> Screen:
        code = await linking.create_code(ctx.session, ctx.account.id)
        return Screen(
            f"Отправьте боту в другом мессенджере:\n/link {code}\n\nКод действует 10 минут.",
            [back("profile"), home_button()],
        )

    # ---------- события ----------

    async def cb_events(self, ctx: Ctx) -> Screen:
        items = await events.list_active(ctx.session)
        if not items:
            return Screen("Сейчас нет открытых событий.", [home_button()])
        rows = [
            [button(f"{_kind(e)}: {e.title}{_parents_mark(e)}"[:120], f"ev:{e.id}")]
            for e in items[:LIST_LIMIT]
        ]
        return Screen("📅 <b>Ближайшие события</b>\n\nВыберите событие:", [*rows, home_button()])

    async def cb_ev(self, ctx: Ctx, event_id: str) -> Screen:
        event = await events.get(ctx.session, int(event_id))
        if event is None or not event.is_active:
            return Screen(texts.REGISTER_ERRORS[RegisterError.EVENT_NOT_FOUND], [back("events")])
        count = await events.participants_count(ctx.session, event.id)
        places = f"{count} из {event.max_participants}" if event.max_participants else str(count)
        icon = "🏕" if event.is_shift else "🎯"
        text = (
            f"{icon} {_kind(event)}: {event.title}\n\n"
            + (f"{event.description}\n\n" if event.description else "")
            + f"📅 {event.date_range}\n"
            f"👶 Возраст: {event.age_range}\n"
            f"💰 {_price(event.price)}\n"
            f"👥 Записались: {places}" + (f"\n{texts.WITH_PARENTS}" if event.with_parents else "")
        )
        rows = [[button("✍️ Продолжить в боте", f"reg:{event.id}")]]
        if ctx.webapp_url:
            rows.append([link("🌐 Открыть форму записи", ctx.webapp_url)])
        rows.extend([back("events", "◀️ К событиям"), home_button()])
        return Screen(text, rows)

    # ---------- заявка (сценарии 6 и 14) ----------

    async def cb_reg(self, ctx: Ctx, event_id: str) -> Screen:
        event = await events.get(ctx.session, int(event_id))
        if event is None or not event.is_active:
            return Screen(texts.REGISTER_ERRORS[RegisterError.EVENT_INACTIVE], [back("events")])
        if await events.slots_left(ctx.session, event) == 0:
            return Screen(texts.REGISTER_ERRORS[RegisterError.NO_SLOTS], [back(f"ev:{event.id}")])
        data = {
            "event_id": event.id,
            "event_title": event.title,
            "shift": event.is_shift,
            "with_parents": event.is_shift and event.with_parents,
        }
        if not event.is_shift:
            data["submitted_by"] = Submitter.PARTICIPANT
            form = self.forms[ctx.inc.user.user_id] = Form("contact", data)
            return await self._ask_contact(ctx, form, f"Запись на «{event.title}».\n\n")
        self.forms[ctx.inc.user.user_id] = Form("who", data)
        return Screen(
            f"Запись на смену «{event.title}».\n\nКто заполняет заявку?",
            [
                [button("👪 Я родитель", "who:g")],
                [button("🙋 Я сам участник", "who:p")],
                back(f"ev:{event.id}", "Отмена"),
            ],
        )

    def _form(self, ctx: Ctx, *steps: str) -> Form | None:
        form = self.forms.get(ctx.inc.user.user_id)
        return form if form is not None and form.step in steps else None

    async def _expired(self, ctx: Ctx) -> Screen:
        return await self.home(ctx, "Заявка прервалась. Начните заново из списка событий.")

    async def cb_who(self, ctx: Ctx, who: str = "") -> Screen:
        form = self._form(ctx, "who")
        submitter = {"g": Submitter.GUARDIAN, "p": Submitter.PARTICIPANT}
        if form is None or who not in submitter:
            return await self._expired(ctx)
        form.data["submitted_by"] = submitter[who]
        form.step = "name"
        if who == "p":
            return Screen("Введите ваши имя и фамилию.")
        past = await registrations.past_participants(ctx.session, ctx.account.id)
        form.data["past"] = past[:LIST_LIMIT]
        if not past:
            return Screen("Введите имя и фамилию ребенка.")
        rows = [[button(name[:120], f"regkid:{i}")] for i, name in enumerate(form.data["past"])]
        return Screen("Выберите ребенка или напишите имя и фамилию.", rows)

    async def cb_regkid(self, ctx: Ctx, index: str) -> Screen:
        form = self._form(ctx, "name")
        past = form.data.get("past", []) if form else []
        i = int(index)
        if form is None or not 0 <= i < len(past):
            return await self._expired(ctx)
        form.data["participant"] = past[i]
        return self._ask_age(form)

    async def input_name(self, ctx: Ctx, form: Form, text: str) -> Screen:
        name = full_name(text)
        if name is None:
            return Screen(core_texts.NAME_HINT)
        form.data["participant"] = name
        return self._ask_age(form)

    def _ask_age(self, form: Form) -> Screen:
        form.step = "age"
        return Screen("Сколько лет участнику будет на начало смены? Напишите число.")

    async def input_age(self, ctx: Ctx, form: Form, text: str) -> Screen:
        age = _int(text)
        if age is None or not 1 <= age <= 99:
            return Screen(texts.REGISTER_ERRORS[RegisterError.BAD_AGE])
        event = await events.get(ctx.session, form.data["event_id"])
        if event is not None and not event.fits_age(age):
            return Screen(
                core_texts.age_out_of_range(event) + "\n\nЕсли ошиблись, напишите возраст еще раз.",
                [back(f"ev:{event.id}")],
            )
        form.data["age"] = age
        form.step = "first_time"
        return Screen(
            "Участник уже был в «Роднике»?",
            [[button("Да", "ft:0"), button("Нет", "ft:1")]],
        )

    async def cb_ft(self, ctx: Ctx, first_time: str = "") -> Screen:
        form = self._form(ctx, "first_time")
        if form is None or first_time not in ("0", "1"):
            return await self._expired(ctx)
        form.data["first_time"] = first_time == "1"
        if form.data["with_parents"]:
            form.step = "companions"
            return Screen(texts.ASK_COMPANIONS, [[button(texts.ONE_PARENT, "alone")]])
        return await self._ask_contact(ctx, form)

    async def input_companions(self, ctx: Ctx, form: Form, text: str) -> Screen:
        name = full_name(text)
        if name is None:
            return Screen(texts.COMPANIONS_BAD_NAME, [[button(texts.ONE_PARENT, "alone")]])
        form.data["companions"] = [name]
        return await self._ask_contact(ctx, form)

    async def cb_alone(self, ctx: Ctx) -> Screen:
        form = self._form(ctx, "companions")
        if form is None:
            return await self._expired(ctx)
        form.data["companions"] = []
        return await self._ask_contact(ctx, form)

    def _by_participant(self, form: Form) -> bool:
        """Смену заполняет сам участник: админ позвонит родителю."""
        return form.data["shift"] and form.data["submitted_by"] == Submitter.PARTICIPANT

    async def _ask_contact(self, ctx: Ctx, form: Form, head: str = "") -> Screen:
        """Прошлый контакт с кнопками или ввод ФИО."""
        kind = EventKind.SHIFT if form.data["shift"] else EventKind.EVENT
        contact = await registrations.last_contact(ctx.session, ctx.account.id, kind)
        if contact is None:
            return self._ask_contact_name(form, head)
        form.step = "contact"
        form.data["last"] = (contact.name, contact.phone)
        if not form.data["shift"]:
            return Screen(
                f"{head}Записать: {contact.name}, {contact.phone}?",
                [[button("✅ Это я", "cok"), button("✏️ Другие данные", "cedit")]],
            )
        note = texts.PARENT_CALL + "\n\n" if self._by_participant(form) else ""
        return Screen(
            f"{note}Родитель: {contact.name}, {contact.phone}",
            [[button("✅ Верно", "cok"), button("✏️ Указать другого", "cedit")]],
        )

    def _ask_contact_name(self, form: Form, head: str = "") -> Screen:
        form.step = "guardian_name"
        if not form.data["shift"]:
            return Screen(f"{head}Введите ваши фамилию, имя и отчество.")
        if self._by_participant(form):
            return Screen(f"{texts.PARENT_CALL}\n\nВведите ФИО родителя.")
        return Screen("Введите ФИО родителя (законного представителя).")

    async def cb_cok(self, ctx: Ctx) -> Screen:
        form = self._form(ctx, "contact")
        if form is None:
            return await self._expired(ctx)
        form.data["guardian_name"], form.data["guardian_phone"] = form.data["last"]
        return self._review(form)

    async def cb_cedit(self, ctx: Ctx) -> Screen:
        form = self._form(ctx, "contact")
        if form is None:
            return await self._expired(ctx)
        return self._ask_contact_name(form)

    async def input_guardian_name(self, ctx: Ctx, form: Form, text: str) -> Screen:
        name = full_name(text)
        if name is None:
            return Screen(core_texts.NAME_HINT)
        form.data["guardian_name"] = name
        form.step = "phone"
        if not form.data["shift"]:
            return Screen("Ваш телефон, например +7 900 123-45-67.")
        return Screen("Телефон родителя, например +7 900 123-45-67.")

    async def input_phone(self, ctx: Ctx, form: Form, text: str) -> Screen:
        if registrations.normalize_phone(text) is None:
            return Screen(texts.REGISTER_ERRORS[RegisterError.BAD_PHONE])
        form.data["guardian_phone"] = text
        return self._review(form)

    def _review(self, form: Form) -> Screen:
        """Проверка заявки и согласие одним экраном."""
        form.step = "consent"
        d = form.data
        if d["shift"]:
            first = "впервые" if d["first_time"] else "уже был"
            lines = (
                f"Смена: {d['event_title']}\n"
                f"Участник: {d['participant']}, {d['age']} лет\n"
                f"В лагере: {first}\n"
                + _companions_line(_going_with_child(d))
                + f"Родитель: {d['guardian_name']}, {d['guardian_phone']}"
            )
        else:
            lines = (
                f"Мероприятие: {d['event_title']}\n"
                f"Участник: {d['guardian_name']}\n"
                f"Телефон: {d['guardian_phone']}"
            )
        return Screen(
            f"Проверьте заявку:\n\n{lines}\n\n{texts.CONSENT}",
            [[button("✅ Согласен", "consent")], back("home", "Отмена")],
        )

    async def cb_consent(self, ctx: Ctx) -> Screen:
        form = self._form(ctx, "consent")
        if form is None:
            return await self._expired(ctx)
        self.forms.pop(ctx.inc.user.user_id, None)
        d = form.data
        guardian = Guardian(d["guardian_name"], d["guardian_phone"])
        if d["shift"]:
            details = {
                "participant_name": d["participant"],
                "age_at_start": d["age"],
                "first_time": d["first_time"],
                "companions": _going_with_child(d),
            }
        else:
            details = {"participant_name": d["guardian_name"]}
        try:
            await registrations.register(
                ctx.session,
                ctx.account.id,
                d["event_id"],
                guardian=guardian,
                submitted_by=d["submitted_by"],
                consent=True,
                admins=ctx.admins,
                **details,
            )
        except RegistrationError as e:
            return Screen(
                texts.REGISTER_ERRORS[e.reason],
                [back(f"ev:{d['event_id']}", "К событию"), home_button()],
                stickers.ERROR,
            )
        if not d["shift"]:
            return Screen(
                f"✅ Заявка принята!\n\nМероприятие: {d['event_title']}\n"
                f"Участник: {d['guardian_name']}\n\nАдминистратор свяжется с вами.",
                [[button("📞 Есть вопросы", "faq:contacts")], home_button()],
                stickers.SUCCESS,
            )
        return Screen(
            f"✅ Заявка принята!\n\nСмена: {d['event_title']}\nУчастник: {d['participant']}\n\n"
            + core_texts.next_steps(d["first_time"]),
            [
                [button("➕ Записать еще одного ребенка", f"reg:{d['event_id']}")],
                [button("📞 Есть вопросы", "faq:contacts")],
                home_button(),
            ],
            stickers.SUCCESS,
        )

    # ---------- мои записи ----------

    async def cb_regs(self, ctx: Ctx, head: str = "📋 Мои записи") -> Screen:
        regs = await registrations.list_for_account(ctx.session, ctx.account.id)
        if not regs:
            return Screen(
                f"{head}\n\nАктивных записей нет.",
                [[button("📅 События", "events")], home_button()],
            )
        rows = [
            [
                button(
                    f"{core_texts.STATUS_ICONS[r.status]} {r.display_name}: {r.event.title}"[:120],
                    f"myreg:{r.id}",
                )
            ]
            for r in regs[:LIST_LIMIT]
        ]
        return Screen(head, [*rows, home_button()])

    async def cb_myreg(self, ctx: Ctx, reg_id: str) -> Screen:
        reg = await registrations.get_for_account(ctx.session, ctx.account.id, int(reg_id))
        if reg is None:
            return await self.cb_regs(ctx, "Запись не найдена.")
        rows: Rows = []
        if reg.status != RegistrationStatus.CANCELLED:
            rows.append([button("❌ Отменить запись", f"regcancel:{reg.id}")])
        if reg.event.is_shift:
            contact = f"Родитель: {reg.guardian_name}, {reg.guardian_phone}"
        else:
            contact = f"Телефон: {reg.guardian_phone}"
        return Screen(
            f"📋 {_kind(reg.event)}: {reg.event.title}\n\n"
            f"Участник: {reg.display_name}\n"
            + _companions_line(reg.companions)
            + f"Даты: {reg.event.date_range}\n"
            f"{contact}\n"
            f"Статус: {core_texts.STATUS_LABELS[reg.status]}",
            [*rows, back("regs")],
        )

    async def cb_regcancel(self, ctx: Ctx, reg_id: str) -> Screen:
        ok = await registrations.cancel_own(ctx.session, ctx.account.id, int(reg_id))
        return await self.cb_regs(ctx, "Запись отменена." if ok else "Запись не найдена.")

    # ---------- админ: меню и статистика ----------

    async def cb_adm_menu(self, ctx: Ctx) -> Screen:
        return Screen(
            "⚙️ Панель управления\n\nПодробное управление участниками в веб-админке.",
            [
                *([[link("🌐 Веб-админка", ctx.admin_url)]] if ctx.admin_url else []),
                [button("📊 Статистика", "adm:stats")],
                [button("📅 События", "adm:events")],
                [button("📝 Записи", "adm:regs")],
                [button("📢 Рассылка", "adm:bc")],
                home_button(),
            ],
        )

    async def cb_adm_stats(self, ctx: Ctx) -> Screen:
        a = await accounts.stats(ctx.session)
        r = await registrations.stats(ctx.session)
        return Screen(
            "📊 Статистика\n\n"
            f"Заявители: за день {a['today']}, за неделю {a['week']}, "
            f"за месяц {a['month']}, всего {a['total']}\n"
            f"Записи: всего {r['total']}, подтверждено {r['confirmed']}, ожидают {r['pending']}",
            [back("adm")],
        )

    # ---------- админ: события ----------

    async def cb_adm_events(self, ctx: Ctx, head: str = "📅 Управление событиями") -> Screen:
        rows = []
        for e in (await events.list_all(ctx.session))[:LIST_LIMIT]:
            count = await events.participants_count(ctx.session, e.id)
            mark = "🟢" if e.is_active else "⚪"
            rows.append([button(f"{mark} {e.title} ({count})"[:120], f"adm:ev:{e.id}")])
        return Screen(head, [*rows, [button("➕ Создать событие", "adm:evnew")], back("adm")])

    async def cb_adm_ev(self, ctx: Ctx, event_id: str) -> Screen:
        event = await events.get(ctx.session, int(event_id))
        if event is None:
            return await self.cb_adm_events(ctx, "Событие не найдено.")
        count = await events.participants_count(ctx.session, event.id)
        limit = event.max_participants or "без ограничений"
        return Screen(
            f"{event.title} ({'активно' if event.is_active else 'выключено'})\n"
            f"Тип: {_kind(event)}\n\n"
            + (f"{event.description}\n\n" if event.description else "")
            + f"📅 {event.date_range}\n👶 {event.age_range}\n💰 {_price(event.price)}\n"
            f"👥 {count}, мест: {limit}",
            [
                [
                    button(
                        "⏸ Выключить" if event.is_active else "▶️ Включить", f"adm:evtg:{event.id}"
                    )
                ],
                [button("👥 Участники", f"adm:evppl:{event.id}")],
                [button("🗑 Удалить", f"adm:evdel:{event.id}")],
                back("adm:events"),
            ],
        )

    async def cb_adm_evtg(self, ctx: Ctx, event_id: str) -> Screen:
        event = await events.get(ctx.session, int(event_id))
        if event is not None:
            await events.set_active(ctx.session, event.id, not event.is_active)
        return await self.cb_adm_ev(ctx, event_id)

    async def cb_adm_evppl(self, ctx: Ctx, event_id: str) -> Screen:
        regs = await registrations.list_for_event(ctx.session, int(event_id))
        lines = [
            f"{i}. {core_texts.STATUS_ICONS[r.status]} {r.display_name}, {r.guardian_phone}"
            for i, r in enumerate(regs, 1)
        ]
        return Screen(
            "👥 Участники\n\n" + ("\n".join(lines) if lines else "Пока никого."),
            [back(f"adm:ev:{event_id}")],
        )

    async def cb_adm_evdel(self, ctx: Ctx, event_id: str) -> Screen:
        return Screen(
            "Удалить событие вместе со всеми записями?",
            [
                [button("Да, удалить", f"adm:evdelok:{event_id}")],
                back(f"adm:ev:{event_id}", "Отмена"),
            ],
        )

    async def cb_adm_evdelok(self, ctx: Ctx, event_id: str) -> Screen:
        ok = await events.delete(ctx.session, int(event_id))
        return await self.cb_adm_events(ctx, "Событие удалено." if ok else "Событие не найдено.")

    async def cb_adm_evnew(self, ctx: Ctx) -> Screen:
        self.forms[ctx.inc.user.user_id] = Form("ev_title")
        return Screen("Название события?")

    async def input_ev_title(self, ctx: Ctx, form: Form, text: str) -> Screen:
        form.data["title"] = text[:256]
        form.step = "ev_desc"
        return Screen("Описание или «—».")

    async def input_ev_desc(self, ctx: Ctx, form: Form, text: str) -> Screen:
        form.data["description"] = None if text in SKIP else text
        form.step = "ev_dates"
        return Screen("Даты: ДД.ММ.ГГГГ - ДД.ММ.ГГГГ, одна дата начала или «—».")

    async def input_ev_dates(self, ctx: Ctx, form: Form, text: str) -> Screen:
        if text not in SKIP:
            parts = [p for p in text.replace("—", "-").replace("–", "-").split("-") if p.strip()]
            try:
                dates = [_parse_date(p) for p in parts]
            except ValueError:
                dates = []
            if len(dates) not in (1, 2) or (len(dates) == 2 and dates[1] < dates[0]):
                return Screen("Не понял даты. Пример: 01.07.2026 - 15.07.2026")
            form.data["start_date"] = dates[0]
            form.data["end_date"] = dates[1] if len(dates) == 2 else None
        form.step = "ev_price"
        return Screen("Цена в рублях, 0 если бесплатно.")

    async def _number(self, form: Form, text: str, key: str, step: str, ask: str) -> Screen:
        """Число или «—»; при ошибке остаемся на шаге."""
        value = None if text in SKIP else _int(text)
        if text not in SKIP and (value is None or value < 0):
            return Screen("Нужно целое число или «—».")
        # 0 для цены значит бесплатно, для остальных полей ограничения нет
        form.data[key] = (value or 0) if key == "price" else (value or None)
        form.step = step
        return Screen(ask)

    async def input_ev_price(self, ctx: Ctx, form: Form, text: str) -> Screen:
        return await self._number(
            form, text, "price", "ev_limit", "Лимит мест или «—», если без ограничений."
        )

    async def input_ev_limit(self, ctx: Ctx, form: Form, text: str) -> Screen:
        return await self._number(
            form, text, "max_participants", "ev_age_min", "Возраст от (лет) или «—»."
        )

    async def input_ev_age_min(self, ctx: Ctx, form: Form, text: str) -> Screen:
        return await self._number(form, text, "age_min", "ev_age_max", "Возраст до (лет) или «—».")

    async def input_ev_age_max(self, ctx: Ctx, form: Form, text: str) -> Screen:
        screen = await self._number(form, text, "age_max", "ev_confirm", "")
        if form.step != "ev_confirm":
            return screen
        d = form.data
        return Screen(
            "Создать событие?\n\n"
            f"{d['title']}\n{d.get('description') or ''}\n"
            f"Даты: {d.get('start_date') or '—'} – {d.get('end_date') or '—'}\n"
            f"Цена: {_price(d['price'])}\n"
            f"Мест: {d.get('max_participants') or 'без ограничений'}\n"
            f"Возраст: {d.get('age_min') or '—'} – {d.get('age_max') or '—'}",
            [[button("✅ Создать", "adm:evok")], back("adm:events", "Отмена")],
        )

    async def cb_adm_evok(self, ctx: Ctx) -> Screen:
        form = self._form(ctx, "ev_confirm")
        if form is None:
            return await self.cb_adm_events(ctx, "Форма устарела, начните заново.")
        self.forms.pop(ctx.inc.user.user_id, None)
        event = await events.create(ctx.session, **form.data)
        return await self.cb_adm_ev(ctx, str(event.id))

    # ---------- админ: записи ----------

    async def cb_adm_regs(self, ctx: Ctx) -> Screen:
        rows = []
        for e in (await events.list_all(ctx.session))[:LIST_LIMIT]:
            count = await events.participants_count(ctx.session, e.id)
            rows.append([button(f"{e.title} ({count})"[:120], f"adm:regsev:{e.id}")])
        return Screen("📝 Записи по событиям", [*rows, back("adm")])

    async def cb_adm_regsev(self, ctx: Ctx, event_id: str) -> Screen:
        regs = await registrations.list_for_event(ctx.session, int(event_id))
        rows = [
            [
                button(
                    f"{core_texts.STATUS_ICONS[r.status]} {r.display_name}"[:120], f"adm:reg:{r.id}"
                )
            ]
            for r in regs[:LIST_LIMIT]
        ]
        text = "Записи" if regs else "Записей нет."
        return Screen(text, [*rows, back("adm:regs")])

    async def cb_adm_reg(self, ctx: Ctx, reg_id: str, head: str = "") -> Screen:
        reg = await registrations.get_full(ctx.session, int(reg_id))
        if reg is None:
            return Screen("Запись не найдена.", [back("adm:regs")])
        first = {True: "впервые", False: "уже был", None: "не указано"}[reg.first_time]
        text = (
            (f"{head}\n\n" if head else "") + f"📝 {reg.event.title}\n\n"
            f"Участник: {reg.display_name}\n"
            f"Возраст на начало смены: {reg.age_at_start or '—'}\n"
            f"Город: {reg.city or '—'}\n"
            f"В лагере: {first}\n"
            + _companions_line(reg.companions)
            + f"Ответственный взрослый: {reg.guardian_name}, {reg.guardian_phone}\n"
            f"Подал: {core_texts.SUBMITTER_LABELS.get(reg.submitted_by, reg.submitted_by)}"
            f" ({reg.account.full_name})\n"
            f"Статус: {core_texts.STATUS_LABELS[reg.status]}"
        )
        if reg.submitted_by != Submitter.GUARDIAN:
            text += "\n\n⚠️ Свяжитесь со взрослым перед подтверждением."
        return Screen(
            text,
            [
                [
                    button("✅ Подтвердить", f"adm:st:{reg.id}:confirmed"),
                    button("🕐 Ожидание", f"adm:st:{reg.id}:waitlist"),
                ],
                [button("❌ Отменить", f"adm:st:{reg.id}:cancelled")],
                back(f"adm:regsev:{reg.event_id}"),
            ],
        )

    async def cb_adm_st(self, ctx: Ctx, reg_id: str = "", status: str = "") -> Screen:
        if _int(reg_id) is None or status not in set(RegistrationStatus):
            return await self.home(ctx, texts.UNKNOWN)
        reg = await registrations.set_status(ctx.session, int(reg_id), RegistrationStatus(status))
        if reg is None:
            return Screen("Запись не найдена.", [back("adm:regs")])
        return await self.cb_adm_reg(ctx, reg_id, "Статус изменен, заявитель получит уведомление.")

    # ---------- админ: рассылка ----------

    async def cb_adm_bc(self, ctx: Ctx) -> Screen:
        self.forms[ctx.inc.user.user_id] = Form("bc_text")
        return Screen(
            "Отправьте текст рассылки. Без разметки, до 4000 символов.", [back("adm", "Отмена")]
        )

    async def input_bc_text(self, ctx: Ctx, form: Form, text: str) -> Screen:
        form.data["text"] = text
        form.step = "bc_confirm"
        return Screen(
            f"Предпросмотр:\n\n{text}",
            [[button("✅ Отправить всем", "adm:bcok")], back("adm", "Отмена")],
        )

    async def cb_adm_bcok(self, ctx: Ctx) -> Screen:
        form = self._form(ctx, "bc_confirm")
        if form is None:
            return Screen("Рассылка устарела, начните заново.", [back("adm")])
        self.forms.pop(ctx.inc.user.user_id, None)
        count = await notifications.broadcast(ctx.session, form.data["text"])
        return Screen(f"📢 Поставлено в очередь сообщений: {count}", [back("adm")])
