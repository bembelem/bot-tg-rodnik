"""Редактируемый контент справки ботов

Revision ID: f6a8b0c2d4e6
Revises: e5f7a9b1c3d4
Create Date: 2026-11-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from rodnik.core.content import CONTENT_DEFAULTS

revision: str = "f6a8b0c2d4e6"
down_revision: str | None = "e5f7a9b1c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "bot_content",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.func.now(), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("label", sa.String(128), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.UniqueConstraint("key"),
    )
    table = sa.table(
        "bot_content",
        sa.column("key", sa.String),
        sa.column("label", sa.String),
        sa.column("value", sa.Text),
    )
    op.bulk_insert(
        table,
        [
            {"key": key, "label": label, "value": value}
            for key, (label, value) in CONTENT_DEFAULTS.items()
        ],
    )


def downgrade() -> None:
    op.drop_table("bot_content")
