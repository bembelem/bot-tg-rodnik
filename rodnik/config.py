from pathlib import Path
from urllib.parse import urljoin

from pydantic_settings import BaseSettings, SettingsConfigDict

from rodnik.core.models import Channel
from rodnik.core.services.accounts import Recipient

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # Telegram (имена как в старом .env, чтобы не ломать деплой)
    BOT_TOKEN: str = ""
    TELEGRAM_PROXY: str = ""
    ADMIN_IDS: list[int] = []

    # MAX, бот запускается только если задан токен
    MAX_BOT_TOKEN: str = ""
    MAX_ADMIN_IDS: list[int] = []

    DB_URL: str = "sqlite+aiosqlite:///data/db.sqlite3"
    # адрес WebApp, например https://your-app.amvera.io/webapp/
    WEBAPP_URL: str = ""

    # веб-админка /admin, подключается только если заданы все три
    ADMIN_PANEL_USER: str = ""
    ADMIN_PANEL_PASSWORD: str = ""
    ADMIN_PANEL_SECRET: str = ""

    # выгрузка в Google Таблицу, запускается только если заданы ключ и id таблицы.
    # Ключ сервисного аккаунта: JSON целиком или путь к файлу
    GOOGLE_SERVICE_ACCOUNT_JSON: str = ""
    GOOGLE_SHEET_ID: str = ""
    GOOGLE_SYNC_MINUTES: float = 10

    # GitHub Issues для сообщений об ошибках (fine-grained PAT с правом Issues: Write)
    GITHUB_ISSUES_TOKEN: str = ""
    GITHUB_REPO: str = "bembelem/bot-tg-rodnik"

    FORMAT_LOG: str = "{time:YYYY-MM-DD at HH:mm:ss} | {level} | {message}"
    LOG_ROTATION: str = "10 MB"

    @property
    def admin_url(self) -> str:
        """Адрес веб-админки на том же сервере, что и форма. Пусто, если формы нет."""
        return urljoin(self.WEBAPP_URL, "/admin/") if self.WEBAPP_URL else ""

    @property
    def google_sheet_url(self) -> str:
        """Ссылка на Google Таблицу с заявками, если задан GOOGLE_SHEET_ID."""
        return (
            f"https://docs.google.com/spreadsheets/d/{self.GOOGLE_SHEET_ID}/edit"
            if self.GOOGLE_SHEET_ID
            else ""
        )

    @property
    def admins(self) -> set[Recipient]:
        return {(Channel.TELEGRAM, str(i)) for i in self.ADMIN_IDS} | {
            (Channel.MAX, str(i)) for i in self.MAX_ADMIN_IDS
        }
