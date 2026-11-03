"""FastAPI для формы записи (Telegram Mini App).

GET  /api/shifts    активные смены со свободными местами
POST /api/register  заявка на одну или несколько смен

Приложение собирается фабрикой `create_app`, чтобы main и веб-админка подключали
его к общему session_maker.
"""

import hashlib
import hmac
import json
import urllib.parse
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from rodnik.config import ROOT, Settings
from rodnik.core.models import Account, Channel, Submitter
from rodnik.core.services import accounts, events, notifications, registrations
from rodnik.core.services.registrations import (
    Guardian,
    RegisterError,
    RegistrationError,
    normalize_phone,
)

WEBAPP_DIR = ROOT / "webapp"

ERROR_TEXTS = {
    RegisterError.EVENT_NOT_FOUND: "Смена не найдена.",
    RegisterError.EVENT_INACTIVE: "Запись на смену закрыта.",
    RegisterError.CHILD_NOT_FOUND: "Участник не найден.",
    RegisterError.ALREADY_REGISTERED: "Этот участник уже записан на смену.",
    RegisterError.NO_SLOTS: "Мест нет.",
    RegisterError.NO_GUARDIAN: "Укажите ФИО ответственного взрослого.",
    RegisterError.BAD_PHONE: "Неверный номер телефона взрослого.",
    RegisterError.NO_CONSENT: "Без согласия на обработку данных заявку принять нельзя.",
    RegisterError.BAD_AGE: "Проверьте возраст участника.",
}


class ShiftOut(BaseModel):
    id: int
    name: str
    time: str
    # None: без ограничений
    slotsLeft: int | None


class RegisterIn(BaseModel):
    submittedBy: Submitter
    participantName: str = Field(min_length=1, max_length=256)
    age: int | None = None
    city: str | None = Field(default=None, max_length=128)
    firstTime: bool | None = None
    guardianName: str = Field(max_length=256)
    guardianPhone: str = Field(max_length=32)
    consent: bool = False
    shiftIds: list[int] = Field(min_length=1)
    telegramInitData: str | None = None


class ShiftResult(BaseModel):
    shiftId: int
    ok: bool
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


def confirmation_text(participant: str, titles: list[str]) -> str:
    shifts = "\n".join(f"• {t}" for t in titles)
    return (
        "✅ Заявка принята!\n\n"
        f"Участник: {participant}\n"
        f"Смены:\n{shifts}\n\n"
        "Администратор свяжется с ответственным взрослым для подтверждения записи. "
        "Статус можно посмотреть в боте в разделе «Мои записи»."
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
    session_maker: async_sessionmaker[AsyncSession], settings: Settings | None = None
) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Родник WebApp API")
    app.state.session_maker = session_maker
    app.state.settings = settings

    # страница может открываться с другого адреса, чем API
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
        async with request.app.state.session_maker() as session:
            yield session

    SessionDep = Annotated[AsyncSession, Depends(get_session)]

    @app.get("/api/shifts", response_model=list[ShiftOut])
    async def get_shifts(session: SessionDep):
        return [
            ShiftOut(
                id=e.id,
                name=e.title,
                time=e.date_range,
                slotsLeft=await events.slots_left(session, e),
            )
            for e in await events.list_active(session)
        ]

    @app.post("/api/register", response_model=RegisterOut)
    async def register(payload: RegisterIn, session: SessionDep):
        account = await _applicant(session, payload, settings.BOT_TOKEN)
        guardian = Guardian(payload.guardianName, payload.guardianPhone)

        results: list[ShiftResult] = []
        titles: list[str] = []
        for shift_id in dict.fromkeys(payload.shiftIds):
            try:
                reg = await registrations.register(
                    session,
                    account.id,
                    shift_id,
                    participant_name=payload.participantName,
                    guardian=guardian,
                    submitted_by=payload.submittedBy,
                    consent=payload.consent,
                    age_at_start=payload.age,
                    city=payload.city,
                    first_time=payload.firstTime,
                    comment="Заявка через WebApp",
                    admins=settings.admins,
                )
            except RegistrationError as e:
                results.append(
                    ShiftResult(
                        shiftId=shift_id, ok=False, error=e.reason, message=ERROR_TEXTS[e.reason]
                    )
                )
                continue
            results.append(ShiftResult(shiftId=shift_id, ok=True))
            titles.append((await events.get(session, reg.event_id)).title)

        if not titles:
            # не оставляем пустой аккаунт от неудачной заявки
            await session.rollback()
            return RegisterOut(success=False, created=0, results=results)

        await notifications.to_account(
            session, account.id, confirmation_text(payload.participantName.strip(), titles)
        )
        await session.commit()
        return RegisterOut(success=True, created=len(titles), results=results)

    if WEBAPP_DIR.is_dir():
        app.mount("/webapp", StaticFiles(directory=WEBAPP_DIR, html=True), name="webapp")

        @app.get("/", include_in_schema=False)
        async def root():
            return FileResponse(WEBAPP_DIR / "index.html")

    return app
