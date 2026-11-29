import secrets
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.jwt import hash_password
from cobs.models.tournament import Tournament
from cobs.models.user import User
from tests.casual_helpers import add_account_players, admin_headers, make_casual, make_cube
from tests.conftest import NAMES, PW

pytestmark = pytest.mark.asyncio


async def _setup_admin(client: AsyncClient) -> str:
    resp = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    return resp.json()["access_token"]


async def _create_tournament(client: AsyncClient, token: str, name: str) -> uuid.UUID:
    cube = await client.post(
        "/cubes",
        json={"name": f"Cube {name}"},
        headers={"Authorization": f"Bearer {token}"},
    )
    resp = await client.post(
        "/tournaments",
        json={"name": name, "cube_ids": [cube.json()["id"]]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    return uuid.UUID(resp.json()["id"])


def _guest(username: str, tournament_id: uuid.UUID) -> User:
    return User(
        username=username,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        is_guest=True,
        guest_tournament_id=tournament_id,
    )


class TestGuestModel:
    async def test_same_guest_name_in_two_tournaments(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        token = await _setup_admin(client)
        tid_a = await _create_tournament(client, token, "A")
        tid_b = await _create_tournament(client, token, "B")

        db_session.add_all([_guest("Tom", tid_a), _guest("Tom", tid_b)])
        await db_session.commit()

        result = await db_session.execute(
            select(User).where(User.username == "Tom", User.is_guest.is_(True))
        )
        assert len(result.scalars().all()) == 2

    async def test_same_guest_name_twice_in_one_tournament_fails(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        token = await _setup_admin(client)
        tid = await _create_tournament(client, token, "A")

        db_session.add(_guest("Tom", tid))
        await db_session.commit()

        db_session.add(_guest("Tom", tid))
        with pytest.raises(IntegrityError):
            await db_session.commit()

    async def test_guest_cannot_log_in(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        token = await _setup_admin(client)
        tid = await _create_tournament(client, token, "A")
        db_session.add(_guest("Tom", tid))
        await db_session.commit()

        r = await client.post(
            "/auth/login", json={"username": "Tom", "password": "irgendwas1"}
        )
        assert r.status_code == 401

    async def test_account_with_guest_name_logs_in(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        token = await _setup_admin(client)
        tid = await _create_tournament(client, token, "A")
        db_session.add(_guest("Tom", tid))
        await db_session.commit()

        reg = await client.post(
            "/auth/register", json={"username": "Tom", "password": PW, **NAMES}
        )
        assert reg.status_code == 201
        account_id = reg.json()["user_id"]

        r = await client.post("/auth/login", json={"username": "Tom", "password": PW})
        assert r.status_code == 200
        assert r.json()["user_id"] == account_id

    async def test_new_tournament_has_join_token(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        token = await _setup_admin(client)
        tid_a = await _create_tournament(client, token, "A")
        tid_b = await _create_tournament(client, token, "B")

        a = await db_session.get(Tournament, tid_a)
        b = await db_session.get(Tournament, tid_b)
        assert len(a.join_token) >= 20
        assert len(b.join_token) >= 20
        assert a.join_token != b.join_token

    async def test_photos_required_follows_casual(self):
        assert Tournament(is_casual=True).photos_required is False
        assert Tournament(is_casual=False).photos_required is True


def _jpeg() -> bytes:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(buf, format="JPEG")
    return buf.getvalue()


async def _player_headers(client: AsyncClient, i: int) -> dict:
    r = await client.post(
        "/auth/login", json={"username": f"Spieler {i}", "password": PW}
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


class TestCasualFlow:
    async def test_casual_needs_exactly_one_cube(self, client: AsyncClient):
        ah = await admin_headers(client)
        c1 = await make_cube(client, ah, "A")
        c2 = await make_cube(client, ah, "B")
        for cube_ids in ([], [c1, c2]):
            r = await client.post(
                "/tournaments",
                json={"name": "Mittwoch", "is_casual": True, "cube_ids": cube_ids},
                headers=ah,
            )
            assert r.status_code == 422
            assert r.json()["detail"] == "cube_ids: Casual-Turnier braucht genau einen Cube"

    async def test_casual_response_has_flag(self, client: AsyncClient):
        ah = await admin_headers(client)
        cube = await make_cube(client, ah)
        r = await client.post(
            "/tournaments",
            json={"name": "Mittwoch", "is_casual": True, "cube_ids": [cube]},
            headers=ah,
        )
        assert r.status_code == 201
        assert r.json()["is_casual"] is True
        tid = r.json()["id"]
        detail = (await client.get(f"/tournaments/{tid}")).json()
        assert detail["is_casual"] is True
        listed = (await client.get("/tournaments", headers=ah)).json()
        assert listed[0]["is_casual"] is True

    async def test_normal_tournament_flags_false(self, client: AsyncClient):
        ah = await admin_headers(client)
        r = await client.post("/tournaments", json={"name": "Normal"}, headers=ah)
        assert r.status_code == 201
        assert r.json()["is_casual"] is False
        tid = r.json()["id"]
        await add_account_players(client, tid, 1)
        detail = (await client.get(f"/tournaments/{tid}")).json()
        assert detail["is_casual"] is False
        assert detail["players"][0]["is_guest"] is False

    async def test_casual_rejects_voting_status(self, client: AsyncClient):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah))
        r = await client.patch(
            f"/tournaments/{tid}", json={"status": "VOTING"}, headers=ah
        )
        assert r.status_code == 400
        assert r.json()["detail"] == "Casual-Turnier hat kein Voting"
        assert (await client.get(f"/tournaments/{tid}")).json()["status"] == "SETUP"

    async def test_casual_rejects_second_cube(self, client: AsyncClient):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah))
        other = await make_cube(client, ah, "Other")
        r = await client.post(
            f"/tournaments/{tid}/cubes", json={"cube_id": other}, headers=ah
        )
        assert r.status_code == 400
        assert r.json()["detail"] == "Casual-Turnier hat schon einen Cube"

    @pytest.mark.parametrize("n", [6, 8, 10, 11])
    async def test_draft_from_setup_gives_one_pod(self, client: AsyncClient, n):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah))
        await add_account_players(client, tid, n)
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert r.status_code == 201, r.text
        assert [p["pod_size"] for p in r.json()["pods"]] == [n]
        assert (await client.get(f"/tournaments/{tid}")).json()["status"] == "DRAFTING"

    async def test_twelve_players_rejected(self, client: AsyncClient):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah))
        await add_account_players(client, tid, 12)
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert r.status_code == 400
        assert r.json()["detail"] == "Zu viele Spieler für einen Cube (höchstens 11)"

    async def test_swapped_cube_gets_neutral_votes(self, client: AsyncClient):
        ah = await admin_headers(client)
        first = await make_cube(client, ah, "First")
        tid = await make_casual(client, ah, first)
        await add_account_players(client, tid, 8)
        r = await client.delete(f"/tournaments/{tid}/cubes/{first}", headers=ah)
        assert r.status_code == 204
        second = await make_cube(client, ah, "Second")
        r = await client.post(
            f"/tournaments/{tid}/cubes", json={"cube_id": second}, headers=ah
        )
        assert r.status_code == 201
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert r.status_code == 201, r.text
        players = r.json()["pods"][0]["players"]
        assert len(players) == 8
        assert all(pp["vote"] == "NEUTRAL" for pp in players)

    async def test_normal_add_cube_creates_no_votes(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        from cobs.models.vote import CubeVote

        ah = await admin_headers(client)
        r = await client.post("/tournaments", json={"name": "Normal"}, headers=ah)
        tid = r.json()["id"]
        await add_account_players(client, tid, 2)
        cube = await make_cube(client, ah)
        r = await client.post(
            f"/tournaments/{tid}/cubes", json={"cube_id": cube}, headers=ah
        )
        assert r.status_code == 201
        votes = (await db_session.execute(select(CubeVote))).scalars().all()
        assert votes == []

    async def test_cube_too_small_still_422(self, client: AsyncClient):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah, max_players=6))
        await add_account_players(client, tid, 8)
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert r.status_code == 422

    async def test_three_rounds_without_photos(self, client: AsyncClient):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah))
        await add_account_players(client, tid, 8)
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert r.status_code == 201, r.text
        did = r.json()["id"]
        pod_id = r.json()["pods"][0]["id"]
        heads = {}
        players = (await client.get(f"/tournaments/{tid}")).json()["players"]
        for p in players:
            i = int(p["username"].split()[-1])
            heads[p["id"]] = await _player_headers(client, i)

        for swiss_round in (1, 2, 3):
            # Round 2 goes through the per-pod route, so both routes are covered.
            url = (
                f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings"
                if swiss_round == 2
                else f"/tournaments/{tid}/drafts/{did}/pairings"
            )
            r = await client.post(url, json={}, headers=ah)
            assert r.status_code == 201, r.text
            matches = [m for m in r.json() if m["swiss_round"] == swiss_round]
            assert len(matches) == 4
            for m in matches:
                for pid in (m["player1_id"], m["player2_id"]):
                    rr = await client.post(
                        f"/tournaments/{tid}/drafts/{did}/matches/{m['id']}/report",
                        json={"player1_wins": 2, "player2_wins": 1},
                        headers=heads[pid],
                    )
                    assert rr.status_code == 200, rr.text
                assert rr.json()["reported"] is True

    async def test_upload_rejected_in_casual(self, client: AsyncClient, upload_dir):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah))
        await add_account_players(client, tid, 2)
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        did = r.json()["id"]
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/photos/POOL",
            files={"file": ("a.jpg", _jpeg(), "image/jpeg")},
            headers=await _player_headers(client, 1),
        )
        assert r.status_code == 400
        assert r.json()["detail"] == "Casual-Turnier ohne Fotos"
        assert list(upload_dir.iterdir()) == []

    async def test_reset_only_draft_goes_back_to_setup(self, client: AsyncClient):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah))
        await add_account_players(client, tid, 4)
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        did = r.json()["id"]
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/reset", json={"force": False}, headers=ah
        )
        assert r.status_code == 200, r.text
        assert (await client.get(f"/tournaments/{tid}")).json()["status"] == "SETUP"

    async def test_normal_tournament_still_needs_photos(self, client: AsyncClient):
        ah = await admin_headers(client)
        r = await client.post(
            "/test/tournament",
            json={"num_players": 8, "num_cubes": 1, "seed": 42},
            headers=ah,
        )
        tid = r.json()["tournament_id"]
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        did = r.json()["id"]
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/pairings", json={}, headers=ah
        )
        assert r.status_code == 400
        assert r.json()["detail"].startswith("Missing POOL/DECK photos")


def _collect_broadcasts(monkeypatch) -> list[tuple[str, str, dict | None]]:
    """Replace the live-event broadcast with a collector."""
    from cobs.logic.ws_manager import manager

    events: list[tuple[str, str, dict | None]] = []

    async def fake_broadcast(tournament_id: str, event: str, data: dict | None = None):
        events.append((tournament_id, event, data))

    monkeypatch.setattr(manager, "broadcast", fake_broadcast)
    return events


class TestDraftStatusBroadcast:
    async def test_first_casual_draft_broadcasts_status_changed(
        self, client: AsyncClient, monkeypatch
    ):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah))
        await add_account_players(client, tid, 4)
        events = _collect_broadcasts(monkeypatch)
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert r.status_code == 201, r.text
        assert (tid, "draft_created", {"draft_id": r.json()["id"]}) in events
        assert (tid, "status_changed", {"status": "DRAFTING"}) in events

    async def test_second_draft_sends_no_status_changed(
        self, client: AsyncClient, monkeypatch
    ):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah))
        await add_account_players(client, tid, 4)
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert r.status_code == 201, r.text
        events = _collect_broadcasts(monkeypatch)
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert r.status_code == 201, r.text
        assert [e for e in events if e[1] == "draft_created"]
        assert not [e for e in events if e[1] == "status_changed"]


class TestSimulatePhotosCasual:
    async def test_simulate_photos_rejected_in_casual(
        self, client: AsyncClient, db_session: AsyncSession, upload_dir
    ):
        ah = await admin_headers(client)
        r = await client.post(
            "/test/tournament",
            json={"num_players": 4, "num_cubes": 1, "seed": 42},
            headers=ah,
        )
        tid = r.json()["tournament_id"]
        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert r.status_code == 201, r.text
        tournament = await db_session.get(Tournament, uuid.UUID(tid))
        tournament.is_casual = True
        await db_session.commit()

        r = await client.post(
            f"/test/tournaments/{tid}/simulate-photos",
            json={"incomplete": False},
            headers=ah,
        )
        assert r.status_code == 400
        assert r.json()["detail"] == "Casual-Turnier ohne Fotos"
        assert list(upload_dir.iterdir()) == []
