"""Мультиканальность: identities вместо parents.telegram_id, коды привязки, очередь отправки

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
    op.create_table(
        "identities",
        *_base_columns(),
        sa.Column("parent_id", sa.Integer(), sa.ForeignKey("parents.id"), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("external_id", sa.String(64), nullable=False),
        sa.UniqueConstraint("channel", "external_id"),
    )
    op.create_index("ix_identities_parent_id", "identities", ["parent_id"])

    # отрицательные telegram_id это анонимные заявки из WebApp, у них нет аккаунта
    op.execute(
        "INSERT INTO identities (parent_id, channel, external_id) "
        "SELECT id, 'telegram', CAST(telegram_id AS TEXT) FROM parents WHERE telegram_id > 0"
    )

    with op.batch_alter_table("parents", recreate="always") as batch:
        batch.drop_column("telegram_id")

    op.create_table(
        "link_codes",
        *_base_columns(),
        sa.Column("code", sa.String(16), nullable=False, unique=True),
        sa.Column("parent_id", sa.Integer(), sa.ForeignKey("parents.id"), nullable=False),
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

    with op.batch_alter_table("parents", recreate="always") as batch:
        batch.add_column(sa.Column("telegram_id", sa.BigInteger(), nullable=True))
    op.execute(
        "UPDATE parents SET telegram_id = ("
        "SELECT CAST(external_id AS INTEGER) FROM identities "
        "WHERE identities.parent_id = parents.id AND channel = 'telegram' LIMIT 1)"
    )
    # родители без Telegram (только MAX) при откате получают псевдо-id, как анонимные
    op.execute("UPDATE parents SET telegram_id = -id WHERE telegram_id IS NULL")
    with op.batch_alter_table("parents", recreate="always") as batch:
        batch.alter_column("telegram_id", nullable=False)
        batch.create_unique_constraint("uq_parents_telegram_id", ["telegram_id"])

    op.drop_index("ix_identities_parent_id", "identities")
    op.drop_table("identities")
