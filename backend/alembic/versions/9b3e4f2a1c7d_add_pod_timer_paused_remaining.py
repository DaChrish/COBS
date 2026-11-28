"""add pod timer paused remaining

Revision ID: 9b3e4f2a1c7d
Revises: 71fb0d5d7d8e
Create Date: 2026-11-29 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "9b3e4f2a1c7d"
down_revision: Union[str, Sequence[str], None] = "71fb0d5d7d8e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("pods", sa.Column("timer_paused_remaining", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("pods", "timer_paused_remaining")
