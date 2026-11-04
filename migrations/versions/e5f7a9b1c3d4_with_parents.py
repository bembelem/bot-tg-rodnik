"""Смены с родителями: галочка у события и сопровождающие в заявке

Revision ID: e5f7a9b1c3d4
Revises: d4e6f8a0b2c3
Create Date: 2026-11-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5f7a9b1c3d4"
down_revision: str | None = "d4e6f8a0b2c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("events") as batch:
        batch.add_column(
            sa.Column("with_parents", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    with op.batch_alter_table("registrations") as batch:
        batch.add_column(sa.Column("companion1", sa.String(256), nullable=True))
        batch.add_column(sa.Column("companion2", sa.String(256), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("registrations") as batch:
        batch.drop_column("companion2")
        batch.drop_column("companion1")
    with op.batch_alter_table("events") as batch:
        batch.drop_column("with_parents")
