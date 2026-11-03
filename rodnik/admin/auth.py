import hashlib
import secrets

from sqladmin.authentication import AuthenticationBackend
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request

from rodnik.config import Settings


class PasswordAuth(AuthenticationBackend):
    """Один логин и пароль из .env."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings.ADMIN_PANEL_SECRET)
        # strict: действия админки идут GET-запросами, cookie не должна уходить с чужих сайтов
        self.middlewares = [
            Middleware(
                SessionMiddleware,
                secret_key=settings.ADMIN_PANEL_SECRET,
                session_cookie="rodnik_admin",
                max_age=7 * 24 * 3600,
                same_site="strict",
            )
        ]
        self._user = settings.ADMIN_PANEL_USER
        self._password = settings.ADMIN_PANEL_PASSWORD
        # смена логина или пароля в .env завершает старые сессии
        self._token = hashlib.sha256(f"{self._user}:{self._password}".encode()).hexdigest()

    async def login(self, request: Request) -> bool:
        form = await request.form()
        user = str(form.get("username", "")).encode()
        password = str(form.get("password", "")).encode()
        ok = secrets.compare_digest(user, self._user.encode())
        ok &= secrets.compare_digest(password, self._password.encode())
        if ok:
            request.session["admin"] = self._token
        return ok

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        return request.session.get("admin") == self._token
