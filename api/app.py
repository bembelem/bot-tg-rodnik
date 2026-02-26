"""
FastAPI-бэкенд для WebApp лагеря «Родник».

Эндпоинты:
  GET  /api/shifts     → список активных событий как смены для формы
  POST /api/register   → принять заявку из WebApp

Запускается рядом с ботом через asyncio.gather() в bot/main.py
или отдельно: uvicorn api.app:app --host 0.0.0.0 --port 8000
"""

import hashlib
import hmac
import json
import urllib.parse
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger
from pydantic import BaseModel, Field

from bot.config import bot, settings
from bot.dao.dao import EventDAO, ParentDAO, ChildDAO, RegistrationDAO
from bot.dao.database import async_session_maker
from bot.user.schemas import RegistrationCreate, TelegramIDFilter


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic-схемы запросов / ответов
# ─────────────────────────────────────────────────────────────────────────────

class ShiftOut(BaseModel):
    id: int
    name: str
    time: str          # "01.07 — 14.07.2025"
    slotsLeft: int     # -1 означает «без ограничений»


class RegisterIn(BaseModel):
    parentName: str = Field(..., min_length=3)
    childName: str = Field(..., min_length=3)
    phone: str = Field(..., min_length=11)
    shiftIds: list[int] = Field(..., min_length=1)
    shiftNames: list[str] = []
    # Опциональные поля от Telegram WebApp
    telegramInitData: Optional[str] = None


# ─────────────────────────────────────────────────────────────────────────────
# Проверка Telegram initData (HMAC-SHA256)
# ─────────────────────────────────────────────────────────────────────────────

def verify_telegram_init_data(init_data: str) -> Optional[dict]:
    """
    Верифицирует initData от Telegram WebApp.
    Возвращает словарь с данными пользователя или None если подпись не верна.
    """
    try:
        parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None

        # Строка для проверки — sorted key=value, разделитель \n
        data_check_string = "\n".join(
            f"{k}={v}" for k, v in sorted(parsed.items())
        )
        secret_key = hmac.new(b"WebAppData", settings.BOT_TOKEN.encode(), hashlib.sha256).digest()
        expected_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

        if not hmac.compare_digest(expected_hash, received_hash):
            return None

        # Возвращаем user-объект если есть
        user_str = parsed.get("user")
        if user_str:
            return json.loads(user_str)
        return {}
    except Exception as e:
        logger.warning(f"Ошибка верификации initData: {e}")
        return None


# ─────────────────────────────────────────────────────────────────────────────
# FastAPI app
# ─────────────────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("FastAPI WebApp-сервер запущен")
    yield
    logger.info("FastAPI WebApp-сервер остановлен")


app = FastAPI(title="Родник WebApp API", lifespan=lifespan)

# CORS — разрешаем всё для Telegram WebApp (он грузит страницу с внешнего URL)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/shifts
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/shifts", response_model=list[ShiftOut])
async def get_shifts():
    """Возвращает список активных событий в формате, понятном WebApp-форме."""
    async with async_session_maker() as session:
        events = await EventDAO.get_active_events(session=session)
        result = []
        for event in events:
            count = await EventDAO.get_participants_count(session=session, event_id=event.id)
            if event.max_participants is not None:
                slots_left = max(0, event.max_participants - count)
            else:
                slots_left = 999   # «без ограничений» — покажем большое число

            result.append(ShiftOut(
                id=event.id,
                name=event.title,
                time=event.date_range,
                slotsLeft=slots_left,
            ))
        return result


# ─────────────────────────────────────────────────────────────────────────────
# POST /api/register
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/register")
async def register(payload: RegisterIn):
    """
    Принимает заявку из WebApp:
    1. Верифицирует telegramInitData (если есть)
    2. Ищет/создаёт родителя в БД
    3. Создаёт записи на каждую выбранную смену
    4. Уведомляет всех админов
    5. Отправляет подтверждение пользователю (если есть telegram_id)
    """
    telegram_user: Optional[dict] = None
    telegram_id: Optional[int] = None

    # ── 1. Верификация Telegram initData ──
    if payload.telegramInitData:
        telegram_user = verify_telegram_init_data(payload.telegramInitData)
        if telegram_user is None:
            logger.warning("Получен невалидный telegramInitData")
            # Не блокируем, просто не будем привязывать к TG-профилю
        else:
            telegram_id = telegram_user.get("id")

    async with async_session_maker() as session:
        # ── 2. Найти или создать родителя ──
        parent = None
        if telegram_id:
            parent = await ParentDAO.find_one_or_none(
                session=session,
                filters=TelegramIDFilter(telegram_id=telegram_id)
            )

        # Если родитель не найден — создаём анонимную запись
        # (без telegram_id, чтобы не нарушать уникальность)
        if parent is None:
            # Создаём через ORM напрямую, т.к. telegram_id может быть None
            from bot.dao.models import Parent as ParentModel
            parent_kwargs = {
                "first_name": payload.parentName.split()[0] if payload.parentName else None,
                "last_name": " ".join(payload.parentName.split()[1:]) or None,
                "phone": payload.phone,
            }
            if telegram_id:
                parent_kwargs["telegram_id"] = telegram_id
                if telegram_user:
                    parent_kwargs["username"] = telegram_user.get("username")
            else:
                # Анонимные записи: используем временный «псевдо-ID»
                # чтобы не нарушать NOT NULL. В реальном проекте лучше
                # сделать telegram_id nullable в модели.
                # Здесь кладём отрицательный хэш от телефона как уникальный ID.
                phone_hash = int(hashlib.md5(payload.phone.encode()).hexdigest(), 16) % (10**15)
                parent_kwargs["telegram_id"] = -phone_hash  # отрицательный → анонимный

            parent_obj = ParentModel(**parent_kwargs)
            session.add(parent_obj)
            try:
                await session.flush()
            except Exception:
                # Уже существует (дублированный телефон) → ищем существующего
                await session.rollback()
                # Повторно ищем по отрицательному ID
                from sqlalchemy.future import select
                from bot.dao.models import Parent as ParentModel2
                phone_hash = int(hashlib.md5(payload.phone.encode()).hexdigest(), 16) % (10**15)
                result = await session.execute(
                    select(ParentModel2).filter_by(telegram_id=-phone_hash)
                )
                parent_obj = result.scalar_one_or_none()
                if not parent_obj:
                    raise HTTPException(status_code=500, detail="Ошибка создания записи")
            parent = parent_obj

        # ── 3. Создать записи на каждую смену ──
        created_regs = []
        skipped = []
        for shift_id in payload.shiftIds:
            # Проверяем не записан ли уже
            already = await RegistrationDAO.is_already_registered(
                session=session,
                event_id=shift_id,
                parent_id=parent.id,
                child_id=None
            )
            if already:
                skipped.append(shift_id)
                continue

            reg = await RegistrationDAO.add(
                session=session,
                values=RegistrationCreate(
                    event_id=shift_id,
                    parent_id=parent.id,
                    child_id=None,
                    participant_name=payload.childName,
                    status="pending",
                    comment=f"Заявка через WebApp. Родитель: {payload.parentName}, тел: {payload.phone}",
                )
            )
            created_regs.append(reg)

        await session.commit()

        # ── 4. Уведомить администраторов ──
        shift_names_str = ", ".join(
            payload.shiftNames or [str(sid) for sid in payload.shiftIds]
        )
        admin_text = (
            "📝 <b>Новая заявка через WebApp!</b>\n\n"
            f"👤 Родитель: {payload.parentName}\n"
            f"👶 Ребёнок: {payload.childName}\n"
            f"📞 Телефон: {payload.phone}\n"
            f"📅 Смен(а/ы): {shift_names_str}\n"
        )
        if telegram_id:
            tg_link = f"tg://user?id={telegram_id}"
            admin_text += f"🔗 Telegram: <a href='{tg_link}'>открыть</a> (ID: {telegram_id})\n"
        if skipped:
            admin_text += f"\n⚠️ Уже было записано на: {skipped}"

        for admin_id in settings.ADMIN_IDS:
            try:
                await bot.send_message(admin_id, admin_text)
            except Exception as e:
                logger.error(f"Не удалось уведомить admin {admin_id}: {e}")

        # ── 5. Подтверждение пользователю в Telegram ──
        if telegram_id and created_regs:
            confirm_text = (
                "✅ <b>Заявка принята!</b>\n\n"
                f"👶 Участник: {payload.childName}\n"
                f"📅 Смен(а/ы): {shift_names_str}\n\n"
                "Администратор свяжется с вами для подтверждения записи.\n"
                "Следить за статусом можно в боте: /start"
            )
            try:
                await bot.send_message(telegram_id, confirm_text)
            except Exception as e:
                logger.warning(f"Не удалось отправить подтверждение пользователю {telegram_id}: {e}")

        return {
            "success": True,
            "created": len(created_regs),
            "skipped": len(skipped),
        }


# ─────────────────────────────────────────────────────────────────────────────
# Раздача статики WebApp (HTML-форма)
# ─────────────────────────────────────────────────────────────────────────────
import os
_webapp_dir = os.path.join(os.path.dirname(__file__), "..", "webapp")

if os.path.isdir(_webapp_dir):
    app.mount("/webapp", StaticFiles(directory=_webapp_dir, html=True), name="webapp")

    @app.get("/", include_in_schema=False)
    async def root():
        return FileResponse(os.path.join(_webapp_dir, "index.html"))
