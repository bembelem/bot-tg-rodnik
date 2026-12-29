"""FastAPI для формы записи (Telegram Mini App).

GET  /api/shifts    активные смены и мероприятия со свободными местами
POST /api/prefill   прошлый контакт и дети заявителя по подписи Telegram
POST /api/register  заявка на одну смену или мероприятие

Приложение собирается фабрикой `create_app`, чтобы main и веб-админка подключали
его к общему session_maker.
"""

import hashlib
import hmac
import json
import time
import urllib.parse
from collections.abc import AsyncIterator
from typing import Annotated

from aiogram import Bot
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from rodnik import media
from rodnik.adapters.telegram import stickers
from rodnik.api.rate_limit import RegistrationLimiter
from rodnik.config import ROOT, Settings
from rodnik.core.models import (
    Account,
    Channel,
    Event,
    EventKind,
    RegistrationStatus,
    Submitter,
)
from rodnik.core.services import accounts, events, notifications, registrations
from rodnik.core.services.registrations import (
    Guardian,
    RegisterError,
    RegistrationError,
    normalize_phone,
)

WEBAPP_DIR = ROOT / "webapp"

ERROR_TEXTS = {
    RegisterError.EVENT_NOT_FOUND: "Событие не найдено.",
    RegisterError.EVENT_INACTIVE: "Запись закрыта.",
    RegisterError.CHILD_NOT_FOUND: "Участник не найден.",
    RegisterError.ALREADY_REGISTERED: "Этот участник уже записан.",
    RegisterError.NO_SLOTS: "Мест нет.",
    RegisterError.NO_GUARDIAN: "Укажите ФИО родителя.",
    RegisterError.BAD_PHONE: "Неверный номер телефона.",
    RegisterError.NO_CONSENT: "Без согласия на обработку данных заявку принять нельзя.",
    RegisterError.BAD_AGE: "Проверьте возраст участника.",
    RegisterError.AGE_OUT_OF_RANGE: "Возраст участника не подходит для этой смены.",
    RegisterError.BAD_NAME: "ФИО пишется буквами через пробел или дефис.",
}


class ShiftOut(BaseModel):
    id: int
    kind: EventKind
    name: str
    time: str
    description: str | None
    price: int
    ages: str | None
    ageMin: int | None
    ageMax: int | None
    image: str | None
    withParents: bool
    # None: без ограничений
    slotsLeft: int | None


class PrefillIn(BaseModel):
    telegramInitData: str


class PrefillOut(BaseModel):
    # родитель из прошлых смен
    guardianName: str | None = None
    guardianPhone: str | None = None
    # сам заявитель из прошлых мероприятий
    contactName: str | None = None
    contactPhone: str | None = None
    participants: list[str] = []


class RegisterIn(BaseModel):
    submittedBy: Submitter
    participantName: str = Field(min_length=1, max_length=256)
    age: int | None = None
    city: str | None = Field(default=None, max_length=128)
    firstTime: bool | None = None
    # для мероприятия не нужно: контакт это сам участник
    guardianName: str = Field(default="", max_length=256)
    guardianPhone: str = Field(max_length=32)
    consent: bool = False
    # родители, которые едут с ребенком на смену с родителями
    companions: list[str] = Field(default=[], max_length=2)
    # одна заявка на одно событие: у смен с родителями своя форма
    shiftIds: list[int] = Field(min_length=1, max_length=1)
    telegramInitData: str | None = None


class ShiftResult(BaseModel):
    shiftId: int
    ok: bool
    waitlist: bool = False
    error: RegisterError | None = None
    message: str | None = None


class RegisterOut(BaseModel):
    success: bool
    created: int
    results: list[ShiftResult]


def verify_telegram_init_data(init_data: str, bot_token: str) -> dict | None:
    """Пользователь из initData Telegram WebApp или None, если подпись неверна."""
    if not bot_token:
        return None
    parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        return None
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        return None
    try:
        user = json.loads(parsed.get("user", "null"))
    except ValueError:
        return None
    if not isinstance(user, dict) or "id" not in user:
        return None
    return user


def confirmation_text(
    participant: str, titles: list[str], is_shift: bool = True, waitlist: bool = False
) -> str:
    items = "\n".join(f"• {t}" for t in titles)
    if waitlist:
        return (
            "🕐 Заявка добавлена в лист ожидания!\n\n"
            f"Участник: {participant}\n"
            f"Запись:\n{items}\n\n"
            "Свободные места уже заняты. Если место освободится, администратор свяжется с вами."
        )
    who = "с родителем" if is_shift else "с вами"
    return (
        "✅ Заявка принята!\n\n"
        f"Участник: {participant}\n"
        f"Запись:\n{items}\n\n"
        f"Администратор свяжется {who} для подтверждения записи. "
        "Статус можно посмотреть в боте в разделе «Мои записи»."
    )


def _event_out(event: Event, slots_left: int | None, image: str | None) -> ShiftOut:
    ages = None if event.age_range == "Без ограничений" else event.age_range
    return ShiftOut(
        id=event.id,
        kind=event.kind,
        name=event.title,
        time=event.date_range,
        description=event.description,
        price=event.price,
        ages=ages,
        ageMin=event.age_min,
        ageMax=event.age_max,
        image=image,
        withParents=event.with_parents,
        slotsLeft=slots_left,
    )


async def _applicant(session: AsyncSession, payload: RegisterIn, bot_token: str) -> Account:
    """Заявитель по подписи Telegram, без подписи новый аккаунт без мессенджера."""
    if payload.telegramInitData:
        user = verify_telegram_init_data(payload.telegramInitData, bot_token)
        if user is not None:
            account, _ = await accounts.get_or_create(
                session,
                Channel.TELEGRAM,
                str(user["id"]),
                username=user.get("username"),
                first_name=user.get("first_name"),
                last_name=user.get("last_name"),
            )
            return account
        logger.warning("Неверная подпись telegramInitData, заявка без мессенджера")

    account = Account()
    if payload.submittedBy == Submitter.GUARDIAN:
        first, _, last = payload.guardianName.strip().partition(" ")
        account.first_name = first or None
        account.last_name = last or None
        account.phone = normalize_phone(payload.guardianPhone)
    session.add(account)
    await session.flush()
    return account


def create_app(
    session_maker: async_sessionmaker[AsyncSession],
    settings: Settings | None = None,
    telegram_bot: Bot | None = None,
) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Родник WebApp API")
    app.state.session_maker = session_maker
    app.state.settings = settings
    limiter = RegistrationLimiter()

    # страница может открываться с другого адреса, чем API
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        path = request.url.path
        started = time.perf_counter()
        fwd = request.headers.get("x-forwarded-for") or request.headers.get("x-real-ip")
        ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "-")
        ua = (request.headers.get("user-agent") or "-")[:80]
        try:
            response = await call_next(request)
        except Exception:
            ms = int((time.perf_counter() - started) * 1000)
            logger.exception(f"HTTP 500 {request.method} {path} ({ms}ms) ip={ip} ua={ua}")
            raise
        status = response.status_code
        important = (
            status >= 400
            or path in ("/", "/webapp", "/webapp/")
            or path.startswith("/api/")
            or (path.startswith("/admin") and not path.startswith("/admin/statics/"))
        )
        if important:
            ms = int((time.perf_counter() - started) * 1000)
            msg = f"HTTP {status} {request.method} {path} ({ms}ms) ip={ip} ua={ua}"
            if status >= 500:
                logger.error(msg)
            elif status >= 400:
                logger.warning(msg)
            else:
                logger.info(msg)
        return response

    async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
        async with request.app.state.session_maker() as session:
            yield session

    SessionDep = Annotated[AsyncSession, Depends(get_session)]

    @app.get("/api/shifts", response_model=list[ShiftOut])
    async def get_shifts(session: SessionDep):
        active = await events.list_active(session)
        images = events.assign_images(active, media.preset_urls())
        return [
            _event_out(e, await events.slots_left(session, e), images.get(e.id)) for e in active
        ]

    @app.post("/api/prefill", response_model=PrefillOut)
    async def prefill(payload: PrefillIn, session: SessionDep):
        user = verify_telegram_init_data(payload.telegramInitData, settings.BOT_TOKEN)
        if user is None:
            return PrefillOut()
        account = await accounts.get_by_identity(session, Channel.TELEGRAM, str(user["id"]))
        if account is None:
            return PrefillOut()
        guardian = await registrations.last_contact(session, account.id, EventKind.SHIFT)
        contact = await registrations.last_contact(session, account.id, EventKind.EVENT)
        return PrefillOut(
            guardianName=guardian.name if guardian else None,
            guardianPhone=guardian.phone if guardian else None,
            contactName=contact.name if contact else None,
            contactPhone=contact.phone if contact else None,
            participants=await registrations.past_participants(session, account.id),
        )

    @app.post("/api/register", response_model=RegisterOut)
    async def register(payload: RegisterIn, session: SessionDep):
        user = (
            verify_telegram_init_data(payload.telegramInitData, settings.BOT_TOKEN)
            if payload.telegramInitData else None
        )
        identity = (
            f"telegram:{user['id']}" if user else
            f"phone:{normalize_phone(payload.guardianPhone) or payload.guardianPhone.strip()}"
        )
        # Hash the contact identifier: limiter keeps no raw phone numbers or names.
        identity = hashlib.sha256(identity.encode()).hexdigest()
        participant = hashlib.sha256(
            " ".join(payload.participantName.casefold().split()).encode()
        ).hexdigest()
        reservation, retry = limiter.reserve(identity, payload.shiftIds[0], participant)
        if retry:
            raise HTTPException(
                status_code=429,
                detail=f"Слишком много неудачных попыток. Попробуйте через {retry} сек.",
                headers={"Retry-After": str(retry)},
            )
        account = await _applicant(session, payload, settings.BOT_TOKEN)

        results: list[ShiftResult] = []
        titles: list[str] = []
        is_shift = True
        in_waitlist = False
        for shift_id in dict.fromkeys(payload.shiftIds):
            event = await events.get(session, shift_id)
            is_shift = event is None or event.is_shift
            # на мероприятие человек записывается сам, контакт это он же
            form = (
                {
                    "guardian": Guardian(payload.guardianName, payload.guardianPhone),
                    "submitted_by": payload.submittedBy,
                    "age_at_start": payload.age,
                    "city": payload.city,
                    "first_time": payload.firstTime,
                    "companions": payload.companions,
                }
                if is_shift
                else {
                    "guardian": Guardian(payload.participantName, payload.guardianPhone),
                    "submitted_by": Submitter.PARTICIPANT,
                }
            )
            try:
                reg = await registrations.register(
                    session,
                    account.id,
                    shift_id,
                    participant_name=payload.participantName,
                    consent=payload.consent,
                    comment="Заявка через WebApp",
                    admins=settings.admins,
                    **form,
                )
            except RegistrationError as e:
                results.append(
                    ShiftResult(
                        shiftId=shift_id, ok=False, error=e.reason, message=ERROR_TEXTS[e.reason]
                    )
                )
                continue
            waitlisted = reg.status == RegistrationStatus.WAITLIST
            in_waitlist = in_waitlist or waitlisted
            results.append(ShiftResult(shiftId=shift_id, ok=True, waitlist=waitlisted))
            titles.append((await events.get(session, reg.event_id)).title)

        if not titles:
            # не оставляем пустой аккаунт от неудачной заявки
            await session.rollback()
            return RegisterOut(success=False, created=0, results=results)

        await notifications.to_account(
            session,
            account.id,
            confirmation_text(payload.participantName.strip(), titles, is_shift, in_waitlist),
        )
        await session.commit()
        if user is not None and telegram_bot is not None:
            try:
                await telegram_bot.send_sticker(
                    chat_id=int(user["id"]), sticker=stickers.SUCCESS
                )
            except Exception as exc:
                logger.warning(f"Не удалось отправить WebApp-стикер Telegram: {exc!r}")
        limiter.success(reservation)
        return RegisterOut(success=True, created=len(titles), results=results)

    uploads = media.uploads_dir(settings)
    uploads.mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=uploads), name="media")

    if WEBAPP_DIR.is_dir():
        app.mount("/webapp", StaticFiles(directory=WEBAPP_DIR, html=True), name="webapp")

        @app.get("/", include_in_schema=False)
        async def root():
            return FileResponse(WEBAPP_DIR / "index.html")

    return app
