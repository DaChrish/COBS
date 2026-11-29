"""Round trip of the roles-and-areas migration on a real PostgreSQL.

Runs only when COBS_PG_MIGRATION_URL is set, e.g.
postgresql+asyncpg://drafttool:drafttool@localhost:55433/drafttool

WARNING: this test drops and recreates the schema "public" of that database.
Point it only at a throwaway database, never at one whose data you need.
"""
import asyncio
import os
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import create_async_engine

from cobs.config import settings

PG_URL = os.environ.get("COBS_PG_MIGRATION_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="COBS_PG_MIGRATION_URL not set")

PREV = "5d2f8b1e7a34"
BACKEND_DIR = Path(__file__).resolve().parent.parent


def _run(statements: list[tuple[str, dict]]) -> list[list]:
    async def go():
        engine = create_async_engine(PG_URL)
        try:
            out = []
            async with engine.begin() as conn:
                for sql, params in statements:
                    result = await conn.execute(sa.text(sql), params)
                    out.append(
                        [row[0] for row in result.all()] if result.returns_rows else []
                    )
            return out
        finally:
            await engine.dispose()

    return asyncio.run(go())


def q(sql: str) -> list:
    return _run([(sql, {})])[0]


def _seed_legacy_data() -> None:
    """Data as the schema at PREV knows it: three users, two of them admins,
    two tournaments with cube and player each, one draft, pod and match."""
    ids = {name: str(uuid.uuid4()) for name in (
        "admin", "alt2", "spieler", "t1", "t2", "c1", "c2", "tc1", "tc2",
        "tp1", "tp2", "d1", "p1", "m1",
    )}
    stmts = []
    for name, is_admin in (("admin", True), ("alt2", True), ("spieler", False)):
        stmts.append((
            "INSERT INTO users (id, username, password_hash, is_admin) "
            "VALUES (:id, :name, 'x', :is_admin)",
            {"id": ids[name], "name": name, "is_admin": is_admin},
        ))
    for n in ("1", "2"):
        stmts += [
            (
                "INSERT INTO tournaments (id, name, status, join_code, max_rounds, "
                "join_token) VALUES (:id, :name, 'SETUP', :code, 3, :token)",
                {"id": ids["t" + n], "name": "Turnier " + n, "code": "CODE000" + n,
                 "token": "token-" + n},
            ),
            (
                "INSERT INTO cubes (id, name, description) VALUES (:id, :name, '')",
                {"id": ids["c" + n], "name": "Cube " + n},
            ),
            (
                "INSERT INTO tournament_cubes (id, tournament_id, cube_id) "
                "VALUES (:id, :t, :c)",
                {"id": ids["tc" + n], "t": ids["t" + n], "c": ids["c" + n]},
            ),
            (
                "INSERT INTO tournament_players (id, tournament_id, user_id, "
                "match_points, game_wins, game_losses, dropped) "
                "VALUES (:id, :t, :u, 0, 0, 0, false)",
                {"id": ids["tp" + n], "t": ids["t" + n], "u": ids["spieler"]},
            ),
        ]
    stmts += [
        (
            "INSERT INTO drafts (id, tournament_id, round_number, status) "
            "VALUES (:id, :t, 1, 'ACTIVE')",
            {"id": ids["d1"], "t": ids["t1"]},
        ),
        (
            "INSERT INTO pods (id, draft_id, tournament_cube_id, pod_number, pod_size) "
            "VALUES (:id, :d, :tc, 1, 2)",
            {"id": ids["p1"], "d": ids["d1"], "tc": ids["tc1"]},
        ),
        (
            "INSERT INTO matches (id, pod_id, swiss_round, player1_id, player1_wins, "
            "player2_wins, is_bye, reported, has_conflict) "
            "VALUES (:id, :p, 1, :tp, 0, 0, true, false, false)",
            {"id": ids["m1"], "p": ids["p1"], "tp": ids["tp1"]},
        ),
    ]
    _run(stmts)


def test_roles_migration_roundtrip(monkeypatch):
    # alembic/env.py reads the URL from cobs.config.settings
    monkeypatch.setattr(settings, "database_url", PG_URL)
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))

    _run([("DROP SCHEMA public CASCADE", {}), ("CREATE SCHEMA public", {})])
    command.upgrade(cfg, PREV)
    _seed_legacy_data()

    command.upgrade(cfg, "head")
    assert q("SELECT username FROM users WHERE is_sysadmin ORDER BY 1") == [
        "admin",
        "alt2",
    ]
    assert q("SELECT count(*) FROM tournaments WHERE area_id IS NULL") == [0]
    assert q("SELECT count(DISTINCT area_id) FROM tournaments") == [1]
    assert q("SELECT name FROM areas WHERE is_default") == ["Standard"]
    assert q("SELECT count(*) FROM tournament_team_members") == [4]

    command.downgrade(cfg, PREV)
    assert q("SELECT username FROM users WHERE is_admin ORDER BY 1") == [
        "admin",
        "alt2",
    ]
    assert q("SELECT count(*) FROM pg_type WHERE typname = 'arearoletype'") == [0]
    assert q("SELECT count(*) FROM matches") == [1]

    command.upgrade(cfg, "head")
