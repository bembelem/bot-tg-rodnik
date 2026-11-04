"""Веб-админка на SQLAdmin по адресу /admin."""

from loguru import logger
from sqladmin import Admin
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.applications import Starlette

from rodnik.admin.auth import PasswordAuth
from rodnik.admin.views import (
    AccountAdmin,
    ChildAdmin,
    DeliveryAdmin,
    EventAdmin,
    IdentityAdmin,
    RegistrationAdmin,
)
from rodnik.config import Settings

VIEWS = (RegistrationAdmin, EventAdmin, AccountAdmin, ChildAdmin, DeliveryAdmin, IdentityAdmin)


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
        title="Родник: админка",
        authentication_backend=PasswordAuth(settings),
    )
    for view in VIEWS:
        admin.add_view(view)
    for view in admin.views:
        if isinstance(view, RegistrationAdmin):
            view.admins = settings.admins
        if isinstance(view, EventAdmin):
            view.settings = settings
    return admin
