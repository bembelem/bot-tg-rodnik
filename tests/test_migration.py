"""Миграция существующей базы: telegram_id переезжает в identities без потери данных."""

import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parent.parent


def alembic_config(db: Path) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return cfg


def test_upgrade_moves_telegram_ids(tmp_path, monkeypatch):
    db = tmp_path / "db.sqlite3"
    monkeypatch.setenv("DB_URL", f"sqlite+aiosqlite:///{db.as_posix()}")
    cfg = alembic_config(db)

    command.upgrade(cfg, "a1b2c3d4e5f6")
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO parents (id, telegram_id, first_name) VALUES (1, 555, 'Анна')")
        conn.execute("INSERT INTO parents (id, telegram_id, first_name) VALUES (2, -42, 'Аноним')")
        conn.execute(
            "INSERT INTO children (parent_id, first_name, last_name) VALUES (1, 'Петя', 'Иванов')"
        )

    command.upgrade(cfg, "head")
    with sqlite3.connect(db) as conn:
        identities = conn.execute(
            "SELECT parent_id, channel, external_id FROM identities"
        ).fetchall()
        columns = [r[1] for r in conn.execute("PRAGMA table_info(parents)")]
        names = conn.execute("SELECT first_name FROM parents ORDER BY id").fetchall()
        kids = conn.execute("SELECT parent_id FROM children").fetchall()

    assert identities == [(1, "telegram", "555")]
    assert "telegram_id" not in columns
    assert names == [("Анна",), ("Аноним",)]
    assert kids == [(1,)]

    command.downgrade(cfg, "a1b2c3d4e5f6")
    with sqlite3.connect(db) as conn:
        restored = conn.execute("SELECT id, telegram_id FROM parents ORDER BY id").fetchall()
    assert restored == [(1, 555), (2, -2)]
