"""Миграция существующей базы: данные переезжают без потерь и откатываются обратно."""

import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parent.parent


def alembic_config() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return cfg


def test_upgrade_and_downgrade_keep_data(tmp_path, monkeypatch):
    db = tmp_path / "db.sqlite3"
    monkeypatch.setenv("DB_URL", f"sqlite+aiosqlite:///{db.as_posix()}")
    cfg = alembic_config()

    command.upgrade(cfg, "a1b2c3d4e5f6")
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO parents (id, telegram_id, first_name, last_name, phone) "
            "VALUES (1, 555, 'Анна', 'Иванова', '+79001234567')"
        )
        conn.execute("INSERT INTO parents (id, telegram_id, first_name) VALUES (2, -42, 'Аноним')")
        conn.execute(
            "INSERT INTO children (id, parent_id, first_name, last_name) "
            "VALUES (1, 1, 'Петя', 'Иванов')"
        )
        conn.execute("INSERT INTO events (id, title) VALUES (1, 'Смена')")
        conn.execute("INSERT INTO registrations (event_id, parent_id, child_id) VALUES (1, 1, 1)")

    command.upgrade(cfg, "head")
    with sqlite3.connect(db) as conn:
        identities = conn.execute(
            "SELECT account_id, channel, external_id FROM identities"
        ).fetchall()
        columns = [r[1] for r in conn.execute("PRAGMA table_info(accounts)")]
        names = conn.execute("SELECT first_name FROM accounts ORDER BY id").fetchall()
        kids = conn.execute("SELECT account_id FROM children").fetchall()
        reg = conn.execute(
            "SELECT account_id, guardian_name, guardian_phone, submitted_by, consent_at, paid "
            "FROM registrations"
        ).fetchone()
        fk_targets = {
            row[2]
            for table in ("children", "registrations", "identities", "link_codes")
            for row in conn.execute(f"PRAGMA foreign_key_list({table})")
        }

    assert identities == [(1, "telegram", "555")]
    assert "telegram_id" not in columns
    assert names == [("Анна",), ("Аноним",)]
    assert kids == [(1,)]
    assert "parents" not in fk_targets and "accounts" in fk_targets
    # согласие раньше не спрашивали, поэтому оно пустое
    assert reg == (1, "Анна Иванова", "+79001234567", "guardian", None, 0)

    command.downgrade(cfg, "a1b2c3d4e5f6")
    with sqlite3.connect(db) as conn:
        restored = conn.execute("SELECT id, telegram_id FROM parents ORDER BY id").fetchall()
        reg_parent = conn.execute("SELECT parent_id FROM registrations").fetchone()
    assert restored == [(1, 555), (2, -2)]
    assert reg_parent == (1,)


def test_event_kind_defaults_to_shift(tmp_path, monkeypatch):
    db = tmp_path / "db.sqlite3"
    monkeypatch.setenv("DB_URL", f"sqlite+aiosqlite:///{db.as_posix()}")
    cfg = alembic_config()

    command.upgrade(cfg, "b7c1e9a2d4f0")
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO events (id, title) VALUES (1, 'Смена')")

    command.upgrade(cfg, "head")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT kind FROM events").fetchall() == [("shift",)]

    command.downgrade(cfg, "b7c1e9a2d4f0")
    with sqlite3.connect(db) as conn:
        columns = [r[1] for r in conn.execute("PRAGMA table_info(events)")]
    assert "kind" not in columns


def test_event_image_column(tmp_path, monkeypatch):
    db = tmp_path / "db.sqlite3"
    monkeypatch.setenv("DB_URL", f"sqlite+aiosqlite:///{db.as_posix()}")
    cfg = alembic_config()

    command.upgrade(cfg, "head")
    with sqlite3.connect(db) as conn:
        columns = [r[1] for r in conn.execute("PRAGMA table_info(events)")]
    assert "image" in columns

    command.downgrade(cfg, "c3d5e7f9a1b2")
    with sqlite3.connect(db) as conn:
        columns = [r[1] for r in conn.execute("PRAGMA table_info(events)")]
    assert "image" not in columns


def test_with_parents_columns(tmp_path, monkeypatch):
    db = tmp_path / "db.sqlite3"
    monkeypatch.setenv("DB_URL", f"sqlite+aiosqlite:///{db.as_posix()}")
    cfg = alembic_config()

    command.upgrade(cfg, "d4e6f8a0b2c3")
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO events (id, title) VALUES (1, 'Смена')")

    command.upgrade(cfg, "head")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT with_parents FROM events").fetchall() == [(0,)]
        columns = [r[1] for r in conn.execute("PRAGMA table_info(registrations)")]
    assert {"companion1", "companion2"} <= set(columns)

    command.downgrade(cfg, "d4e6f8a0b2c3")
    with sqlite3.connect(db) as conn:
        columns = [r[1] for r in conn.execute("PRAGMA table_info(registrations)")]
    assert "companion1" not in columns
