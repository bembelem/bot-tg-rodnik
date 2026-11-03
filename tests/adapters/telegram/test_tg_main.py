"""Миграции при старте rodnik.main: новая база и старая база main без alembic_version."""

import sqlite3

from rodnik.main import migrate


def tables(db) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_migrate_creates_fresh_database(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_URL", "")  # migrate меняет окружение, monkeypatch вернет его
    db = tmp_path / "data" / "db.sqlite3"

    migrate(f"sqlite+aiosqlite:///{db.as_posix()}")

    assert {"accounts", "identities", "registrations", "deliveries"} <= tables(db)


def test_migrate_adopts_database_created_without_alembic(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_URL", "")
    db = tmp_path / "db.sqlite3"
    url = f"sqlite+aiosqlite:///{db.as_posix()}"
    # схема из начальной миграции main, но без таблицы версий alembic
    with sqlite3.connect(db) as conn:
        conn.executescript(
            """
            CREATE TABLE parents (id INTEGER PRIMARY KEY, created_at TIMESTAMP,
                updated_at TIMESTAMP, telegram_id BIGINT UNIQUE, username VARCHAR(64),
                first_name VARCHAR(128), last_name VARCHAR(128), phone VARCHAR(20));
            CREATE TABLE children (id INTEGER PRIMARY KEY, created_at TIMESTAMP,
                updated_at TIMESTAMP, parent_id INTEGER, first_name VARCHAR(128),
                last_name VARCHAR(128), birth_date DATE, notes TEXT);
            CREATE TABLE events (id INTEGER PRIMARY KEY, created_at TIMESTAMP,
                updated_at TIMESTAMP, title VARCHAR(256), description TEXT,
                start_date DATE, end_date DATE, price INTEGER, max_participants INTEGER,
                age_min INTEGER, age_max INTEGER, is_active BOOLEAN);
            CREATE TABLE registrations (id INTEGER PRIMARY KEY, created_at TIMESTAMP,
                updated_at TIMESTAMP, event_id INTEGER, parent_id INTEGER, child_id INTEGER,
                participant_name VARCHAR(256), status VARCHAR(32), comment TEXT);
            INSERT INTO parents (id, telegram_id, first_name) VALUES (1, 555, 'Анна');
            """
        )

    migrate(url)

    assert {"accounts", "identities", "alembic_version"} <= tables(db)
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT external_id FROM identities").fetchall() == [("555",)]
