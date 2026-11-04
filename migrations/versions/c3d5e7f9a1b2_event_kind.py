"""Тип события: смена или мероприятие

Revision ID: c3d5e7f9a1b2
Revises: b7c1e9a2d4f0
Create Date: 2026-11-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3d5e7f9a1b2"
down_revision: str | None = "b7c1e9a2d4f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # все старые события были сменами
    with op.batch_alter_table("events") as batch:
        batch.add_column(sa.Column("kind", sa.String(16), nullable=False, server_default="shift"))


def downgrade() -> None:
    with op.batch_alter_table("events") as batch:
        batch.drop_column("kind")
