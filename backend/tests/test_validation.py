import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.jwt import hash_password
from cobs.models.tournament import TournamentPlayer
from cobs.models.user import User
from tests.conftest import PW

pytestmark = pytest.mark.asyncio


def _h(resp) -> dict:
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _add_legacy_user(db: AsyncSession, username: str, password: str) -> None:
    """Insert a user directly, bypassing the API rules (pre-existing account)."""
    db.add(User(username=username, password_hash=hash_password(password)))
    await db.commit()


async def _join_code(client: AsyncClient) -> str:
    admin = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    t = await client.post("/tournaments", json={"name": "T"}, headers=_h(admin))
    return t.json()["join_code"]


class TestAuthValidation:
    async def test_register_trims_username(self, client: AsyncClient):
        r = await client.post("/auth/register", json={"username": "  Max  ", "password": PW})
        assert r.status_code == 201
        me = await client.get("/auth/me", headers=_h(r))
        assert me.json()["username"] == "Max"

    async def test_register_trimmed_duplicate_is_conflict(self, client: AsyncClient):
        await client.post("/auth/register", json={"username": "Max", "password": PW})
        r = await client.post("/auth/register", json={"username": "Max ", "password": PW})
        assert r.status_code == 409

    @pytest.mark.parametrize("name", ["", "   ", "x" * 51])
    async def test_register_rejects_bad_username(self, client: AsyncClient, name):
        r = await client.post("/auth/register", json={"username": name, "password": PW})
        assert r.status_code == 422
        assert isinstance(r.json()["detail"], str)

    @pytest.mark.parametrize("pw", ["", "1234567"])
    async def test_register_rejects_short_password(self, client: AsyncClient, pw):
        r = await client.post("/auth/register", json={"username": "Max", "password": pw})
        assert r.status_code == 422
        assert "password" in r.json()["detail"]

    async def test_register_errors_joined_into_one_string(self, client: AsyncClient):
        r = await client.post("/auth/register", json={"username": "", "password": "x"})
        assert r.status_code == 422
        detail = r.json()["detail"]
        assert isinstance(detail, str)
        assert detail.startswith("username: ")
        assert "; password: " in detail

    async def test_admin_setup_rejects_short_password(self, client: AsyncClient):
        r = await client.post(
            "/auth/admin/setup", json={"username": "admin", "password": "short"}
        )
        assert r.status_code == 422
        assert "password" in r.json()["detail"]

    async def test_login_trims_username(self, client: AsyncClient):
        await client.post("/auth/register", json={"username": "Max", "password": PW})
        r = await client.post("/auth/login", json={"username": " Max ", "password": PW})
        assert r.status_code == 200

    async def test_legacy_user_with_short_password_and_padded_name_can_login(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "pw")
        r = await client.post("/auth/login", json={"username": "Max ", "password": "pw"})
        assert r.status_code == 200

    async def test_join_creates_user_with_trimmed_name(self, client: AsyncClient):
        code = await _join_code(client)
        r = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": "  Max ", "password": PW},
        )
        assert r.status_code == 200
        me = await client.get("/auth/me", headers=_h(r))
        assert me.json()["username"] == "Max"

    async def test_join_new_user_short_password_rejected(self, client: AsyncClient):
        code = await _join_code(client)
        r = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": "Max", "password": "1234567"},
        )
        assert r.status_code == 422
        assert "password" in r.json()["detail"]

    async def test_join_new_user_blank_username_rejected(self, client: AsyncClient):
        code = await _join_code(client)
        r = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": "   ", "password": PW},
        )
        assert r.status_code == 422
        assert "username" in r.json()["detail"]

    async def test_join_existing_user_short_password_still_works(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "pw")
        code = await _join_code(client)
        r = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": "Max ", "password": "pw"},
        )
        assert r.status_code == 200


class TestPaddedLegacyNames:
    async def test_register_rejected_when_padded_legacy_name_exists(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "pw")
        r = await client.post("/auth/register", json={"username": "Max", "password": PW})
        assert r.status_code == 409

    async def test_admin_setup_rejected_when_padded_legacy_name_exists(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, " admin", "pw")
        r = await client.post(
            "/auth/admin/setup", json={"username": "admin", "password": PW}
        )
        assert r.status_code == 409

    async def test_legacy_padded_user_still_logs_in_after_collision_attempt(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "pw")
        await client.post("/auth/register", json={"username": "Max", "password": PW})
        r = await client.post("/auth/login", json={"username": "Max ", "password": "pw"})
        assert r.status_code == 200

    async def test_join_cannot_create_duplicate_of_padded_legacy_name(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "pw")
        code = await _join_code(client)
        r = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": "Max", "password": PW},
        )
        assert r.status_code == 401
        rows = await db_session.execute(
            select(User).where(func.trim(User.username) == "Max")
        )
        assert len(rows.scalars().all()) == 1

    async def test_join_cannot_create_duplicate_when_trimmed_name_is_ambiguous(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "pw")
        await _add_legacy_user(db_session, " Max", "pw2")
        code = await _join_code(client)
        r = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": "Max", "password": PW},
        )
        assert r.status_code == 401
        rows = await db_session.execute(
            select(User).where(func.trim(User.username) == "Max")
        )
        assert len(rows.scalars().all()) == 2

    async def test_exact_name_wins_when_both_exist(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "legacy-pw")
        await _add_legacy_user(db_session, "Max", "other-pw")
        ids = {
            u.username: str(u.id)
            for u in (await db_session.execute(select(User))).scalars().all()
        }

        r = await client.post("/auth/login", json={"username": "Max ", "password": "legacy-pw"})
        assert r.status_code == 200
        assert r.json()["user_id"] == ids["Max "]

        r = await client.post("/auth/login", json={"username": "Max", "password": "other-pw"})
        assert r.status_code == 200
        assert r.json()["user_id"] == ids["Max"]

    async def test_padded_legacy_name_logs_in_with_trimmed_name(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "pw")
        r = await client.post("/auth/login", json={"username": "Max", "password": "pw"})
        assert r.status_code == 200

    async def test_padded_legacy_name_trimmed_login_wrong_password(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "pw")
        r = await client.post("/auth/login", json={"username": "Max", "password": "wrong"})
        assert r.status_code == 401


NEW_PW = "new-pw-12345"


async def _login(client: AsyncClient, password: str) -> int:
    r = await client.post("/auth/login", json={"username": "Max", "password": password})
    return r.status_code


class TestChangePassword:
    async def test_requires_current_password(self, client: AsyncClient):
        reg = await client.post("/auth/register", json={"username": "Max", "password": PW})
        r = await client.post(
            "/auth/change-password", json={"new_password": NEW_PW}, headers=_h(reg)
        )
        assert r.status_code == 400
        assert r.json()["detail"] == "Aktuelles Passwort ist falsch"
        assert await _login(client, PW) == 200

    async def test_wrong_current_password_rejected(self, client: AsyncClient):
        reg = await client.post("/auth/register", json={"username": "Max", "password": PW})
        r = await client.post(
            "/auth/change-password",
            json={"current_password": "wrong-pw-123", "new_password": NEW_PW},
            headers=_h(reg),
        )
        assert r.status_code == 400
        assert r.json()["detail"] == "Aktuelles Passwort ist falsch"
        assert await _login(client, PW) == 200
        assert await _login(client, NEW_PW) == 401

    async def test_changes_password(self, client: AsyncClient):
        reg = await client.post("/auth/register", json={"username": "Max", "password": PW})
        r = await client.post(
            "/auth/change-password",
            json={"current_password": PW, "new_password": NEW_PW},
            headers=_h(reg),
        )
        assert r.status_code == 200
        assert r.json() == {"ok": True}
        assert await _login(client, NEW_PW) == 200
        assert await _login(client, PW) == 401

    async def test_new_password_too_short(self, client: AsyncClient):
        reg = await client.post("/auth/register", json={"username": "Max", "password": PW})
        r = await client.post(
            "/auth/change-password",
            json={"current_password": PW, "new_password": "1234567"},
            headers=_h(reg),
        )
        assert r.status_code == 422
        assert "new_password" in r.json()["detail"]
        assert await _login(client, PW) == 200

    async def test_admin_impersonating_needs_no_current_password(
        self, client: AsyncClient
    ):
        admin = await client.post(
            "/auth/admin/setup", json={"username": "admin", "password": PW}
        )
        reg = await client.post("/auth/register", json={"username": "Max", "password": PW})
        imp = await client.post(
            "/auth/impersonate",
            json={"user_id": reg.json()["user_id"]},
            headers=_h(admin),
        )
        assert imp.status_code == 200
        r = await client.post(
            "/auth/change-password", json={"new_password": NEW_PW}, headers=_h(imp)
        )
        assert r.status_code == 200
        assert await _login(client, NEW_PW) == 200
        assert await _login(client, PW) == 401


async def _match_setup(client: AsyncClient) -> tuple[dict, str, str, dict, dict]:
    """Test tournament, one draft, round-1 pairings in the first pod.

    Returns (admin headers, tournament id, draft id, a non-bye match, player1 headers).
    """
    admin = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    ah = _h(admin)
    t = await client.post(
        "/test/tournament",
        json={"num_players": 4, "num_cubes": 2, "seed": 42},
        headers=ah,
    )
    tid = t.json()["tournament_id"]
    draft = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    did = draft.json()["id"]
    drafts = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
    pod_id = drafts.json()[0]["pods"][0]["id"]
    pairings = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True},
        headers=ah,
    )
    match = next(m for m in pairings.json() if not m["is_bye"])
    login = await client.post(
        "/auth/login",
        json={"username": match["player1_username"], "password": "test"},
    )
    return ah, tid, did, match, _h(login)


async def _player_stats(db: AsyncSession, match: dict) -> list[tuple]:
    rows = await db.execute(
        select(
            TournamentPlayer.id,
            TournamentPlayer.match_points,
            TournamentPlayer.game_wins,
            TournamentPlayer.game_losses,
        )
        .where(
            TournamentPlayer.id.in_(
                [uuid.UUID(match["player1_id"]), uuid.UUID(match["player2_id"])]
            )
        )
        .order_by(TournamentPlayer.id)
    )
    return [tuple(r) for r in rows.all()]


class TestMatchScoreBounds:
    @pytest.mark.parametrize("p1,p2", [(-1, 0), (3, 0), (0, 50), (2, 2)])
    async def test_report_rejects_impossible_score(
        self, client: AsyncClient, db_session: AsyncSession, p1, p2
    ):
        _, tid, did, match, ph = await _match_setup(client)
        before = await _player_stats(db_session, match)
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{match['id']}/report",
            json={"player1_wins": p1, "player2_wins": p2},
            headers=ph,
        )
        assert r.status_code == 422
        assert isinstance(r.json()["detail"], str)
        assert await _player_stats(db_session, match) == before
        listed = await client.get(f"/tournaments/{tid}/drafts/{did}/matches")
        stored = next(m for m in listed.json() if m["id"] == match["id"])
        assert stored["p1_reported_p1_wins"] is None
        assert stored["p1_reported_p2_wins"] is None

    @pytest.mark.parametrize("p1,p2", [(-1, 0), (3, 0), (2, 2)])
    async def test_resolve_rejects_impossible_score(self, client: AsyncClient, p1, p2):
        ah, tid, did, match, _ = await _match_setup(client)
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{match['id']}/resolve",
            json={"player1_wins": p1, "player2_wins": p2},
            headers=ah,
        )
        assert r.status_code == 422
        assert isinstance(r.json()["detail"], str)

    async def test_two_two_message(self, client: AsyncClient):
        _, tid, did, match, ph = await _match_setup(client)
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{match['id']}/report",
            json={"player1_wins": 2, "player2_wins": 2},
            headers=ph,
        )
        assert r.status_code == 422
        assert r.json()["detail"] == "Ergebnis 2-2 ist nicht möglich"

    @pytest.mark.parametrize("p1,p2", [(0, 0), (1, 1), (2, 1), (0, 2)])
    async def test_report_accepts_valid_score(self, client: AsyncClient, p1, p2):
        _, tid, did, match, ph = await _match_setup(client)
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{match['id']}/report",
            json={"player1_wins": p1, "player2_wins": p2},
            headers=ph,
        )
        assert r.status_code == 200
        assert r.json()["p1_reported_p1_wins"] == p1
        assert r.json()["p1_reported_p2_wins"] == p2
