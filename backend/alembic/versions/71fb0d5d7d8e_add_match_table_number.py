"""add match table number

Revision ID: 71fb0d5d7d8e
Revises: c1d2e3f4a5b6
Create Date: 2026-11-28 12:00:00.000000

"""
from collections import defaultdict
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "71fb0d5d7d8e"
down_revision: Union[str, Sequence[str], None] = "c1d2e3f4a5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("matches", sa.Column("table_number", sa.Integer(), nullable=True))

    # Backfill with the same rule the pairing routes use: each pod owns
    # floor(pod_size / 2) tables in pod_number order, every swiss round starts
    # again at the pod's first table, byes get no table. The original pairing
    # order is unknown for existing rows, so created_at, then id decides.
    conn = op.get_bind()

    pods = conn.execute(
        sa.text("SELECT id, draft_id, pod_number, pod_size FROM pods ORDER BY draft_id, pod_number")
    ).all()
    first_table: dict = {}
    next_start: dict = defaultdict(lambda: 1)
    for pod_id, draft_id, _pod_number, pod_size in pods:
        first_table[pod_id] = next_start[draft_id]
        next_start[draft_id] += pod_size // 2

    matches = conn.execute(
        sa.text(
            "SELECT id, pod_id, swiss_round FROM matches "
            "WHERE is_bye = :false "
            "ORDER BY pod_id, swiss_round, created_at, id"
        ),
        {"false": False},
    ).all()
    updates = []
    counter: dict = {}
    for match_id, pod_id, swiss_round in matches:
        key = (pod_id, swiss_round)
        table = counter.get(key, first_table[pod_id])
        counter[key] = table + 1
        updates.append({"id": match_id, "table_number": table})

    if updates:
        conn.execute(
            sa.text("UPDATE matches SET table_number = :table_number WHERE id = :id"),
            updates,
        )


def downgrade() -> None:
    op.drop_column("matches", "table_number")
