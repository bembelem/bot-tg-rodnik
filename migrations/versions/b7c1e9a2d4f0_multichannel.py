"""Мультиканальность и анкета заявки

- parents -> accounts, parent_id -> account_id: аккаунт это заявитель, не обязательно родитель
- identities вместо accounts.telegram_id
- в заявке контакт ответственного взрослого, кто подал, согласие и поля анкеты из BotMan
- коды привязки и очередь отправки

Revision ID: b7c1e9a2d4f0
Revises: a1b2c3d4e5f6
Create Date: 2026-11-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7c1e9a2d4f0"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.rename_table("parents", "accounts")
    for table in ("children", "registrations"):
        with op.batch_alter_table(table, recreate="always") as batch:
            batch.alter_column("parent_id", new_column_name="account_id")

    op.create_table(
        "identities",
        *_base_columns(),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("external_id", sa.String(64), nullable=False),
        sa.UniqueConstraint("channel", "external_id"),
    )
    op.create_index("ix_identities_account_id", "identities", ["account_id"])

    # отрицательные telegram_id это анонимные заявки из WebApp, у них нет аккаунта в мессенджере
    op.execute(
        "INSERT INTO identities (account_id, channel, external_id) "
        "SELECT id, 'telegram', CAST(telegram_id AS TEXT) FROM accounts WHERE telegram_id > 0"
    )
    with op.batch_alter_table("accounts", recreate="always") as batch:
        batch.drop_column("telegram_id")

    with op.batch_alter_table("registrations", recreate="always") as batch:
        batch.add_column(
            sa.Column("guardian_name", sa.String(256), nullable=False, server_default="")
        )
        batch.add_column(
            sa.Column("guardian_phone", sa.String(20), nullable=False, server_default="")
        )
        batch.add_column(
            sa.Column("submitted_by", sa.String(16), nullable=False, server_default="guardian")
        )
        batch.add_column(sa.Column("consent_at", sa.TIMESTAMP(), nullable=True))
        batch.add_column(sa.Column("age_at_start", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("city", sa.String(128), nullable=True))
        batch.add_column(sa.Column("first_time", sa.Boolean(), nullable=True))
        batch.add_column(sa.Column("paid", sa.Boolean(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("admin_comment", sa.Text(), nullable=True))

    # раньше записывал всегда сам аккаунт: берем его имя и телефон
    op.execute(
        "UPDATE registrations SET "
        "guardian_name = (SELECT trim(coalesce(first_name, '') || ' ' || coalesce(last_name, '')) "
        "FROM accounts WHERE accounts.id = registrations.account_id), "
        "guardian_phone = (SELECT coalesce(phone, '') "
        "FROM accounts WHERE accounts.id = registrations.account_id)"
    )

    op.create_table(
        "link_codes",
        *_base_columns(),
        sa.Column("code", sa.String(16), nullable=False, unique=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(), nullable=False),
    )

    op.create_table(
        "deliveries",
        *_base_columns(),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("external_id", sa.String(64), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sent_at", sa.TIMESTAMP(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_deliveries_pending",
        "deliveries",
        ["id"],
        sqlite_where=sa.text("sent_at IS NULL"),
        postgresql_where=sa.text("sent_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_deliveries_pending", "deliveries")
    op.drop_table("deliveries")
    op.drop_table("link_codes")

    with op.batch_alter_table("registrations", recreate="always") as batch:
        for column in (
            "guardian_name",
            "guardian_phone",
            "submitted_by",
            "consent_at",
            "age_at_start",
            "city",
            "first_time",
            "paid",
            "admin_comment",
        ):
            batch.drop_column(column)

    with op.batch_alter_table("accounts", recreate="always") as batch:
        batch.add_column(sa.Column("telegram_id", sa.BigInteger(), nullable=True))
    op.execute(
        "UPDATE accounts SET telegram_id = ("
        "SELECT CAST(external_id AS INTEGER) FROM identities "
        "WHERE identities.account_id = accounts.id AND channel = 'telegram' LIMIT 1)"
    )
    # аккаунты без Telegram (только MAX) при откате получают псевдо-id, как анонимные
    op.execute("UPDATE accounts SET telegram_id = -id WHERE telegram_id IS NULL")
    with op.batch_alter_table("accounts", recreate="always") as batch:
        batch.alter_column("telegram_id", nullable=False)
        batch.create_unique_constraint("uq_parents_telegram_id", ["telegram_id"])

    op.drop_index("ix_identities_account_id", "identities")
    op.drop_table("identities")

    for table in ("children", "registrations"):
        with op.batch_alter_table(table, recreate="always") as batch:
            batch.alter_column("account_id", new_column_name="parent_id")
    op.rename_table("accounts", "parents")
