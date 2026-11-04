"""Картинки событий: набор по умолчанию в webapp/img/presets и загруженные админом."""

import uuid
from pathlib import Path

from sqlalchemy.engine import make_url

from rodnik.config import ROOT, Settings

PRESETS_DIR = ROOT / "webapp" / "img" / "presets"
PRESETS_URL = "/webapp/img/presets/"
MEDIA_URL = "/media/"
ALLOWED = {".jpg": "jpg", ".jpeg": "jpg", ".png": "png", ".webp": "webp"}
MAX_UPLOAD = 5 * 1024 * 1024


# стоит в шапке формы, поэтому сама событиям не раздается
HERO_URL = PRESETS_URL + "01.webp"


def preset_urls() -> list[str]:
    return [PRESETS_URL + p.name for p in sorted(PRESETS_DIR.glob("*.webp"))]


def auto_presets() -> list[str]:
    return [url for url in preset_urls() if url != HERO_URL]


def uploads_dir(settings: Settings) -> Path:
    """Рядом с базой: на Amvera это постоянный диск /data."""
    url = make_url(settings.DB_URL)
    if url.get_backend_name() == "sqlite" and url.database:
        return Path(url.database).parent / "uploads"
    return ROOT / "data" / "uploads"


def save_upload(settings: Settings, filename: str, content: bytes) -> str:
    """Сохраняет картинку и возвращает ее адрес. ValueError с понятным текстом при ошибке."""
    ext = ALLOWED.get(Path(filename).suffix.lower())
    if ext is None:
        raise ValueError("Картинка должна быть JPG, PNG или WebP.")
    if len(content) > MAX_UPLOAD:
        raise ValueError("Картинка больше 5 МБ.")
    folder = uploads_dir(settings)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    (folder / name).write_bytes(content)
    return MEDIA_URL + name
