"""casual tournaments and guests

Revision ID: e7c4a9d2b6f1
Revises: 9b3e4f2a1c7d
Create Date: 2026-11-29 18:00:00.000000

"""
import secrets
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "e7c4a9d2b6f1"
down_revision: Union[str, Sequence[str], None] = "9b3e4f2a1c7d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "tournaments",
        sa.Column("is_casual", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "tournaments", sa.Column("join_token", sa.String(length=32), nullable=True)
    )

    conn = op.get_bind()
    tournaments = sa.table(
        "tournaments", sa.column("id", sa.Uuid()), sa.column("join_token", sa.String())
    )
    for (tournament_id,) in conn.execute(sa.select(tournaments.c.id)).all():
        conn.execute(
            tournaments.update()
            .where(tournaments.c.id == tournament_id)
            .values(join_token=secrets.token_urlsafe(16))
        )

    op.alter_column("tournaments", "join_token", nullable=False)
    op.create_index(
        "ix_tournaments_join_token", "tournaments", ["join_token"], unique=True
    )

    op.add_column(
        "users",
        sa.Column("is_guest", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("users", sa.Column("guest_tournament_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_users_guest_tournament_id_tournaments",
        "users",
        "tournaments",
        ["guest_tournament_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_index("ix_users_username", table_name="users")
    op.create_index(
        "ix_users_username",
        "users",
        ["username"],
        unique=True,
        postgresql_where=sa.text("NOT is_guest"),
    )
    op.create_unique_constraint(
        "uq_users_guest_tournament_username",
        "users",
        ["guest_tournament_id", "username"],
    )


def downgrade() -> None:
    # Guests may share a name across tournaments; make each name unique before
    # the global unique index on username comes back.
    op.execute(
        "UPDATE users SET username = left(username, 41) || '#' "
        "|| left(CAST(id AS text), 8) WHERE is_guest"
    )
    op.drop_constraint("uq_users_guest_tournament_username", "users", type_="unique")
    op.drop_index("ix_users_username", table_name="users")
    op.create_index("ix_users_username", "users", ["username"], unique=True)
    op.drop_constraint(
        "fk_users_guest_tournament_id_tournaments", "users", type_="foreignkey"
    )
    op.drop_column("users", "guest_tournament_id")
    op.drop_column("users", "is_guest")

    op.drop_index("ix_tournaments_join_token", table_name="tournaments")
    op.drop_column("tournaments", "join_token")
    op.drop_column("tournaments", "is_casual")
