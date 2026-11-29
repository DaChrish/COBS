"""add roles and areas

Areas, area roles (LEAD/TO), tournament teams, users.is_admin renamed to
users.is_sysadmin, users.first_name/last_name and cubes.owner_id.

upgrade puts every existing tournament into the new default area "Standard"
and adds every user with is_admin = true to the team of every existing
tournament.

downgrade loses data on purpose: all areas (including any renamed or added
ones), area roles, tournament teams, first and last names and cube owners are
dropped. users.is_sysadmin goes back to users.is_admin with its values. After
dropping area_roles it also drops the PostgreSQL enum type "arearoletype"
explicitly, so a later upgrade does not fail with "type already exists".

Revision ID: a6c3e9f1d2b8
Revises: 5d2f8b1e7a34
Create Date: 2026-11-29 20:00:00.000000

"""
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "a6c3e9f1d2b8"
down_revision: Union[str, Sequence[str], None] = "5d2f8b1e7a34"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    conn = op.get_bind()

    # 1. Areas with the default area "Standard"
    op.create_table(
        "areas",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index(
        "ix_areas_single_default",
        "areas",
        ["is_default"],
        unique=True,
        postgresql_where=sa.text("is_default"),
        sqlite_where=sa.text("is_default"),
    )
    default_area_id = str(uuid.uuid4())
    conn.execute(
        sa.text(
            "INSERT INTO areas (id, name, is_default, created_at, updated_at) "
            "VALUES (:id, 'Standard', true, now(), now())"
        ),
        {"id": default_area_id},
    )

    # 2. Area roles
    op.create_table(
        "area_roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("area_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.Enum("LEAD", "TO", name="arearoletype"), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["area_id"], ["areas.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("area_id", "user_id", name="uq_area_role_user"),
    )
    op.create_index("ix_area_roles_user_id", "area_roles", ["user_id"])

    # 3. Every tournament belongs to an area; existing ones to the default area
    op.add_column("tournaments", sa.Column("area_id", sa.Uuid(), nullable=True))
    conn.execute(
        sa.text("UPDATE tournaments SET area_id = :id"), {"id": default_area_id}
    )
    op.alter_column("tournaments", "area_id", nullable=False)
    op.create_foreign_key(
        "fk_tournaments_area_id_areas",
        "tournaments",
        "areas",
        ["area_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_tournaments_area_id", "tournaments", ["area_id"])

    # 4. Tournament teams; today's admins join the team of every tournament
    op.create_table(
        "tournament_team_members",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tournament_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["tournament_id"], ["tournaments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tournament_id", "user_id", name="uq_tournament_team_user"
        ),
    )
    op.create_index(
        "ix_tournament_team_members_user_id", "tournament_team_members", ["user_id"]
    )
    pairs = conn.execute(
        sa.text(
            "SELECT t.id, u.id FROM tournaments t CROSS JOIN users u "
            "WHERE u.is_admin"
        )
    ).all()
    if pairs:
        conn.execute(
            sa.text(
                "INSERT INTO tournament_team_members "
                "(id, tournament_id, user_id, created_at, updated_at) "
                "VALUES (:id, :tournament_id, :user_id, now(), now())"
            ),
            [
                {"id": str(uuid.uuid4()), "tournament_id": t_id, "user_id": u_id}
                for t_id, u_id in pairs
            ],
        )

    # 5. is_admin -> is_sysadmin, values kept
    op.alter_column("users", "is_admin", new_column_name="is_sysadmin")

    # 6. Names
    op.add_column(
        "users", sa.Column("first_name", sa.String(length=100), nullable=True)
    )
    op.add_column(
        "users", sa.Column("last_name", sa.String(length=100), nullable=True)
    )

    # 7. Cube owner
    op.add_column("cubes", sa.Column("owner_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_cubes_owner_id_users",
        "cubes",
        "users",
        ["owner_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_cubes_owner_id", "cubes", ["owner_id"])


def downgrade() -> None:
    # 7.
    op.drop_index("ix_cubes_owner_id", table_name="cubes")
    op.drop_constraint("fk_cubes_owner_id_users", "cubes", type_="foreignkey")
    op.drop_column("cubes", "owner_id")

    # 6.
    op.drop_column("users", "last_name")
    op.drop_column("users", "first_name")

    # 5.
    op.alter_column("users", "is_sysadmin", new_column_name="is_admin")

    # 4.
    op.drop_index(
        "ix_tournament_team_members_user_id", table_name="tournament_team_members"
    )
    op.drop_table("tournament_team_members")

    # 3.
    op.drop_index("ix_tournaments_area_id", table_name="tournaments")
    op.drop_constraint(
        "fk_tournaments_area_id_areas", "tournaments", type_="foreignkey"
    )
    op.drop_column("tournaments", "area_id")

    # 2.
    op.drop_index("ix_area_roles_user_id", table_name="area_roles")
    op.drop_table("area_roles")
    sa.Enum(name="arearoletype").drop(op.get_bind(), checkfirst=True)

    # 1.
    op.drop_index("ix_areas_single_default", table_name="areas")
    op.drop_table("areas")
