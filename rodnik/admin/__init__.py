"""Веб-админка на SQLAdmin по адресу /admin."""

from pathlib import Path

from loguru import logger
from sqladmin import Admin
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.applications import Starlette

from rodnik.admin.auth import PasswordAuth
from rodnik.admin.views import (
    AccountAdmin,
    BotContentAdmin,
    DeliveryAdmin,
    EventAdmin,
    IdentityAdmin,
    RegistrationAdmin,
)
from rodnik.config import Settings

TEMPLATES = Path(__file__).parent / "templates"

VIEWS = (RegistrationAdmin, EventAdmin, BotContentAdmin, AccountAdmin, DeliveryAdmin, IdentityAdmin)


def mount(
    app: Starlette, session_maker: async_sessionmaker[AsyncSession], settings: Settings
) -> Admin | None:
    """Подключает админку к приложению. Без логина, пароля и секрета в .env не подключает."""
    if not (
        settings.ADMIN_PANEL_USER and settings.ADMIN_PANEL_PASSWORD and settings.ADMIN_PANEL_SECRET
    ):
        logger.warning(
            "Веб-админка не подключена: задайте ADMIN_PANEL_USER, ADMIN_PANEL_PASSWORD "
            "и ADMIN_PANEL_SECRET"
        )
        return None

    admin = Admin(
        app,
        session_maker=session_maker,
        base_url="/admin",
        title="Эколагерь «Родник»",
        authentication_backend=PasswordAuth(settings),
        # переведенные на русский копии шаблонов SQLAdmin
        templates_dir=str(TEMPLATES),
    )
    admin.google_sheet_url = settings.google_sheet_url
    for view in VIEWS:
        admin.add_view(view)
    for view in admin.views:
        if isinstance(view, RegistrationAdmin):
            view.admins = settings.admins
        if isinstance(view, EventAdmin):
            view.settings = settings
    return admin
