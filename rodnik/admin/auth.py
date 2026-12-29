import hashlib
import secrets

from loguru import logger
from sqladmin.authentication import AuthenticationBackend
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request

from rodnik.config import Settings


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for") or request.headers.get("x-real-ip")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "-"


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
        self._user = settings.ADMIN_PANEL_USER.strip()
        self._password = settings.ADMIN_PANEL_PASSWORD.strip()
        # смена логина или пароля в .env завершает старые сессии
        self._token = hashlib.sha256(f"{self._user}:{self._password}".encode()).hexdigest()

    async def login(self, request: Request) -> bool:
        form = await request.form()
        raw_user = str(form.get("username", ""))
        user = raw_user.strip().lower().encode()
        password = str(form.get("password", "")).strip().encode()
        user_ok = secrets.compare_digest(user, self._user.lower().encode())
        pass_ok = secrets.compare_digest(password, self._password.encode())
        ok = user_ok and pass_ok
        ip = _client_ip(request)
        ua = (request.headers.get("user-agent") or "-")[:80]
        if ok:
            request.session["admin"] = self._token
            logger.info(f"Админка: успешный вход user={raw_user.strip()!r} ip={ip} ua={ua}")
        else:
            logger.warning(
                f"Админка: неудачный вход user={raw_user!r} "
                f"(user_ok={user_ok}, pass_ok={pass_ok}) ip={ip} ua={ua}"
            )
        return ok

    async def logout(self, request: Request) -> bool:
        logger.info(f"Админка: выход ip={_client_ip(request)}")
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        return request.session.get("admin") == self._token
