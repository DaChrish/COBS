import secrets
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.jwt import create_access_token, hash_password
from cobs.models.cube import TournamentCube
from cobs.models.tournament import TournamentPlayer
from cobs.models.user import User
from cobs.models.vote import CubeVote, VoteType
from tests.casual_helpers import add_account_players, admin_headers, make_casual, make_cube
from tests.conftest import PW

pytestmark = pytest.mark.asyncio

GUEST_DENIED = "Gäste haben nur Zugriff auf ihr Turnier"


async def _make_guest(db_session: AsyncSession, tid: str, name: str) -> tuple[str, dict]:
    """Create a guest in tournament tid; returns its TP id and auth headers."""
    tournament_id = uuid.UUID(tid)
    user = User(
        username=name,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        is_guest=True,
        guest_tournament_id=tournament_id,
    )
    db_session.add(user)
    await db_session.flush()
    tp = TournamentPlayer(tournament_id=tournament_id, user_id=user.id)
    db_session.add(tp)
    await db_session.flush()
    tc_result = await db_session.execute(
        select(TournamentCube).where(TournamentCube.tournament_id == tournament_id)
    )
    for tc in tc_result.scalars().all():
        db_session.add(CubeVote(
            tournament_player_id=tp.id,
            tournament_cube_id=tc.id,
            vote=VoteType.NEUTRAL,
        ))
    await db_session.commit()
    token = create_access_token(str(user.id))
    return str(tp.id), {"Authorization": f"Bearer {token}"}


async def _casual_with_guest(client: AsyncClient, db_session: AsyncSession):
    ah = await admin_headers(client)
    tid = await make_casual(client, ah, await make_cube(client, ah))
    tp_id, gh = await _make_guest(db_session, tid, "Tom")
    return ah, tid, tp_id, gh


class TestGuestAccess:
    async def test_me_shows_guest(self, client: AsyncClient, db_session: AsyncSession):
        _, tid, _, gh = await _casual_with_guest(client, db_session)
        r = await client.get("/auth/me", headers=gh)
        assert r.status_code == 200, r.text
        assert r.json()["is_guest"] is True and r.json()["guest_tournament_id"] == tid
        assert r.json()["username"] == "Tom"

    async def test_guest_cannot_use_admin_routes(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        _, tid, _, gh = await _casual_with_guest(client, db_session)
        for method, path in [("GET", "/tournaments"), ("POST", f"/tournaments/{tid}/drafts"),
                             ("PATCH", f"/tournaments/{tid}")]:
            assert (await client.request(method, path, headers=gh)).status_code == 403

    @pytest.mark.parametrize("method,path_tpl,body", [
        ("PUT", "/tournaments/{other}/votes", {"votes": []}),
        ("POST", "/tournaments/join-by-code", {"join_code": "{other_code}"}),
        ("POST", "/auth/change-password", {"new_password": "neu-12345"}),
        ("PATCH", "/tournaments/{other}/players/{other_tp}/drop", None),
    ])
    async def test_guest_blocked_outside_own_tournament(
        self, client: AsyncClient, db_session: AsyncSession, method, path_tpl, body
    ):
        ah, tid, _, gh = await _casual_with_guest(client, db_session)
        r = await client.post("/tournaments", json={"name": "Anderes"}, headers=ah)
        other = r.json()["id"]
        other_code = r.json()["join_code"]
        [other_tp] = await add_account_players(client, other, 1)

        fill = {"other": other, "other_code": other_code, "other_tp": other_tp}
        path = path_tpl.format(**fill)
        if body is not None and "join_code" in body:
            body = {"join_code": body["join_code"].format(**fill)}
        r = await client.request(method, path, json=body, headers=gh)
        assert r.status_code == 403
        assert r.json()["detail"] == "Gäste haben nur Zugriff auf ihr Turnier"

        # The guest did not end up in a second tournament, and nothing was dropped.
        mine = await client.get("/tournaments/mine", headers=gh)
        assert [t["id"] for t in mine.json()] == [tid]
        players = (await client.get(f"/tournaments/{other}")).json()["players"]
        assert [p["dropped"] for p in players] == [False]

    async def test_invalid_tournament_id_counts_as_violation(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        _, _, _, gh = await _casual_with_guest(client, db_session)
        r = await client.put(
            "/tournaments/kein-uuid/votes", json={"votes": []}, headers=gh
        )
        assert r.status_code == 403
        assert r.json()["detail"] == GUEST_DENIED

    async def test_guest_works_in_own_tournament(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        ah = await admin_headers(client)
        tid = await make_casual(client, ah, await make_cube(client, ah))
        heads = {}
        for i in range(1, 9):
            tp_id, gh = await _make_guest(db_session, tid, f"Gast {i}")
            heads[tp_id] = gh

        r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert r.status_code == 201, r.text
        did = r.json()["id"]
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/pairings", json={}, headers=ah
        )
        assert r.status_code == 201, r.text
        match = r.json()[0]

        reporter = match["player1_id"]
        rr = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{match['id']}/report",
            json={"player1_wins": 2, "player2_wins": 0},
            headers=heads[reporter],
        )
        assert rr.status_code == 200, rr.text

        # Voting routes of the own tournament pass the guard (casual has no voting).
        rv = await client.put(
            f"/tournaments/{tid}/votes", json={"votes": []}, headers=heads[reporter]
        )
        assert rv.status_code == 400
        assert rv.json()["detail"] == "Voting is not open"

        rd = await client.patch(
            f"/tournaments/{tid}/players/{reporter}/drop", headers=heads[reporter]
        )
        assert rd.status_code == 200, rd.text

    async def test_impersonated_guest_blocked_in_other_tournament(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        ah, tid, _, gh = await _casual_with_guest(client, db_session)
        guest_id = (await client.get("/auth/me", headers=gh)).json()["id"]
        r = await client.post("/auth/impersonate", json={"user_id": guest_id}, headers=ah)
        assert r.status_code == 200, r.text
        ih = {"Authorization": f"Bearer {r.json()['access_token']}"}

        other = (await client.post("/tournaments", json={"name": "Anderes"}, headers=ah)).json()["id"]
        r = await client.put(f"/tournaments/{other}/votes", json={"votes": []}, headers=ih)
        assert r.status_code == 403
        assert r.json()["detail"] == GUEST_DENIED
        assert (await client.get("/tournaments", headers=ih)).status_code == 403
        # The own tournament still passes the guard.
        r = await client.put(f"/tournaments/{tid}/votes", json={"votes": []}, headers=ih)
        assert r.status_code == 400

    async def test_guest_blocked_on_foreign_photo_routes(
        self, client: AsyncClient, db_session: AsyncSession, upload_dir
    ):
        ah, _, _, gh = await _casual_with_guest(client, db_session)
        other = await make_casual(client, ah, await make_cube(client, ah, "Other"))
        await add_account_players(client, other, 8)
        r = await client.post(f"/tournaments/{other}/drafts", headers=ah)
        assert r.status_code == 201, r.text
        did = r.json()["id"]

        r = await client.post(
            f"/tournaments/{other}/drafts/{did}/photos/POOL",
            files={"file": ("pool.jpg", b"not really a jpeg", "image/jpeg")},
            headers=gh,
        )
        assert r.status_code == 403
        assert r.json()["detail"] == GUEST_DENIED
        r = await client.get(f"/tournaments/{other}/drafts/{did}/photos/mine", headers=gh)
        assert r.status_code == 403
        assert r.json()["detail"] == GUEST_DENIED
        r = await client.delete(
            f"/tournaments/{other}/drafts/{did}/photos/item/{uuid.uuid4()}", headers=gh
        )
        assert r.status_code == 403
        assert r.json()["detail"] == GUEST_DENIED
        assert list(upload_dir.iterdir()) == []

    async def test_mine_lists_only_own(self, client: AsyncClient, db_session: AsyncSession):
        ah, tid, _, gh = await _casual_with_guest(client, db_session)
        other = await make_casual(client, ah, await make_cube(client, ah, "Other"))
        await _make_guest(db_session, other, "Tom")

        r = await client.get("/tournaments/mine", headers=gh)
        assert r.status_code == 200, r.text
        assert [t["id"] for t in r.json()] == [tid]

    async def test_account_unaffected(self, client: AsyncClient):
        ah = await admin_headers(client)
        tids = [
            await make_casual(client, ah, await make_cube(client, ah, f"Cube {n}"))
            for n in ("A", "B")
        ]
        for tid in tids:
            await add_account_players(client, tid, 2)

        login = await client.post(
            "/auth/login", json={"username": "Spieler 1", "password": PW}
        )
        ph = {"Authorization": f"Bearer {login.json()['access_token']}"}
        me = (await client.get("/auth/me", headers=ph)).json()
        assert me["is_guest"] is False and me["guest_tournament_id"] is None

        for tid in tids:
            r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
            assert r.status_code == 201, r.text
            did = r.json()["id"]
            r = await client.post(
                f"/tournaments/{tid}/drafts/{did}/pairings", json={}, headers=ah
            )
            assert r.status_code == 201, r.text
            [match] = r.json()
            rr = await client.post(
                f"/tournaments/{tid}/drafts/{did}/matches/{match['id']}/report",
                json={"player1_wins": 2, "player2_wins": 1},
                headers=ph,
            )
            assert rr.status_code == 200, rr.text
