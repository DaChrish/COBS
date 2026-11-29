"""add tournament optimizer config

Revision ID: 5d2f8b1e7a34
Revises: e7c4a9d2b6f1
Create Date: 2026-11-29 20:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "5d2f8b1e7a34"
down_revision: Union[str, Sequence[str], None] = "e7c4a9d2b6f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # No backfill: existing tournaments stay NULL, i.e. use the shared defaults.
    op.add_column(
        "tournaments",
        sa.Column("optimizer_config", sa.JSON(none_as_null=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("tournaments", "optimizer_config")
