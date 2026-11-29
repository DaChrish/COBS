"""Tournaments belong to an area: create, list, move, and who manages them."""

import uuid
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.models.area import AreaRole, AreaRoleType
from cobs.models.cube import TournamentCube
from cobs.models.draft import Draft, Pod
from cobs.models.match import Match
from cobs.models.tournament import Tournament, TournamentPlayer, TournamentTeamMember
from cobs.models.user import User
from tests.casual_helpers import admin_headers
from tests.roles_world import World, build_world

pytestmark = pytest.mark.asyncio


async def _team(db: AsyncSession, tournament_id: str) -> list[str]:
    rows = await db.execute(
        select(TournamentTeamMember.user_id).where(
            TournamentTeamMember.tournament_id == uuid.UUID(tournament_id)
        )
    )
    return [str(user_id) for user_id in rows.scalars().all()]


async def _add_tournament(db: AsyncSession, name: str, area_id: str, code: str) -> Tournament:
    tournament = Tournament(name=name, join_code=code, area_id=uuid.UUID(area_id))
    db.add(tournament)
    await db.commit()
    return tournament


async def _names(client: AsyncClient, w: World, role: str) -> list[str]:
    r = await client.get("/tournaments", headers=w.headers[role])
    assert r.status_code == 200, r.text
    return [t["name"] for t in r.json()]


async def test_sysadmin_without_area_uses_default(client: AsyncClient, db_session: AsyncSession):
    ah = await admin_headers(client)
    r = await client.post("/tournaments", json={"name": "Neu"}, headers=ah)
    assert r.status_code == 201, r.text
    assert r.json()["area_name"] == "Standard"
    admin_id = (await client.get("/auth/me", headers=ah)).json()["id"]
    assert await _team(db_session, r.json()["id"]) == [admin_id]


async def test_to_creates_in_own_area(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.post(
        "/tournaments", json={"name": "Neu", "area_id": w.ids["A"]}, headers=w.headers["to_a"]
    )
    assert r.status_code == 201 and r.json()["area_id"] == w.ids["A"]
    assert r.json()["area_name"] == "Bereich A"
    assert await _team(db_session, r.json()["id"]) == [w.ids["to_a"]]

    r = await client.post(
        "/tournaments", json={"name": "X", "area_id": w.ids["B"]}, headers=w.headers["to_a"]
    )
    assert (r.status_code, r.json()["detail"]) == (403, "Kein Recht in diesem Bereich")


async def test_area_omitted_with_single_role(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.post("/tournaments", json={"name": "Neu"}, headers=w.headers["to_a"])
    assert r.status_code == 201, r.text
    assert (r.json()["area_id"], r.json()["area_name"]) == (w.ids["A"], "Bereich A")


async def test_area_omitted_with_two_roles(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    db_session.add(AreaRole(
        area_id=uuid.UUID(w.ids["B"]), user_id=uuid.UUID(w.ids["to_a"]), role=AreaRoleType.TO
    ))
    await db_session.commit()
    r = await client.post("/tournaments", json={"name": "Neu"}, headers=w.headers["to_a"])
    assert (r.status_code, r.json()["detail"]) == (422, "area_id: Bitte einen Bereich wählen")


async def test_unknown_area(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    for role in ("sys", "to_a"):
        r = await client.post(
            "/tournaments", json={"name": "Neu", "area_id": str(uuid4())}, headers=w.headers[role]
        )
        assert (r.status_code, r.json()["detail"]) == (404, "Bereich nicht gefunden"), role


async def test_test_tournament_creator_in_team(client: AsyncClient, db_session: AsyncSession):
    ah = await admin_headers(client)
    r = await client.post(
        "/test/tournament", json={"num_players": 2, "num_cubes": 1}, headers=ah
    )
    assert r.status_code == 201, r.text
    tid = r.json()["tournament_id"]
    admin_id = (await client.get("/auth/me", headers=ah)).json()["id"]
    assert await _team(db_session, tid) == [admin_id]
    assert (await client.get(f"/tournaments/{tid}")).json()["area_name"] == "Standard"


async def test_list_is_filtered_without_duplicates(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    t2 = await _add_tournament(db_session, "T2", w.ids["B"], "WORLDT02")
    # lead_a leads A, is in the team of T2 (in B) and also in the team of T (in A).
    db_session.add_all([
        TournamentTeamMember(tournament_id=t2.id, user_id=uuid.UUID(w.ids["lead_a"])),
        TournamentTeamMember(tournament_id=uuid.UUID(w.ids["T"]), user_id=uuid.UUID(w.ids["lead_a"])),
    ])
    await db_session.commit()
    r = await client.post(
        "/tournaments", json={"name": "T3", "area_id": w.ids["A"]}, headers=w.headers["to_a"]
    )
    assert r.status_code == 201, r.text

    assert sorted(await _names(client, w, "lead_a")) == ["T", "T2", "T3"]
    assert sorted(await _names(client, w, "helper")) == ["T"]
    assert await _names(client, w, "lead_b") == ["T2"]
    assert await _names(client, w, "to_a") == ["T3"]
    assert len(await _names(client, w, "sys")) == 3


async def test_list_has_area(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.get("/tournaments", headers=w.headers["helper"])
    assert [(t["area_id"], t["area_name"]) for t in r.json()] == [(w.ids["A"], "Bereich A")]


async def test_lead_manages_any_tournament_of_own_area(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.post(
        "/tournaments", json={"name": "T3", "area_id": w.ids["A"]}, headers=w.headers["to_a"]
    )
    t3 = r.json()["id"]
    assert await _team(db_session, t3) == [w.ids["to_a"]]

    r = await client.patch(f"/tournaments/{t3}", json={"name": "T3b"}, headers=w.headers["lead_a"])
    assert r.status_code == 200, r.text
    assert (r.json()["name"], r.json()["area_name"]) == ("T3b", "Bereich A")
    r = await client.patch(f"/tournaments/{t3}", json={"name": "T3c"}, headers=w.headers["lead_b"])
    assert (r.status_code, r.json()["detail"]) == (403, "Kein Zugriff auf dieses Turnier")


async def test_move_tournament_sysadmin_only(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)

    def patch(role: str, body: dict):
        return client.patch(f"/tournaments/{w.ids['T']}", json=body, headers=w.headers[role])

    # lead_a manages T (in A) but may not move it.
    r = await patch("lead_a", {"area_id": w.ids["B"]})
    assert (r.status_code, r.json()["detail"]) == (403, "Nur Sysadmins verschieben Turniere")
    r = await patch("to_team", {"area_id": w.ids["A"]})
    assert (r.status_code, r.json()["detail"]) == (403, "Nur Sysadmins verschieben Turniere")
    assert (await client.get(f"/tournaments/{w.ids['T']}")).json()["area_id"] == w.ids["A"]

    r = await patch("sys", {"area_id": str(uuid4())})
    assert (r.status_code, r.json()["detail"]) == (404, "Bereich nicht gefunden")

    r = await patch("sys", {"area_id": w.ids["B"]})
    assert r.status_code == 200, r.text
    assert (r.json()["area_id"], r.json()["area_name"]) == (w.ids["B"], "Bereich B")
    assert (await client.get(f"/tournaments/{w.ids['T']}")).json()["area_name"] == "Bereich B"

    r = await patch("sys", {"area_id": None})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("area_id: ")


async def test_public_detail_has_area(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.get(f"/tournaments/{w.ids['T']}")
    assert r.status_code == 200
    assert (r.json()["area_id"], r.json()["area_name"]) == (w.ids["A"], "Bereich A")


async def test_mine_has_area(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.get("/tournaments/mine", headers=w.headers["player"])
    assert [t["area_name"] for t in r.json()] == ["Bereich A"]


async def test_unknown_tournament_404_for_non_sysadmin(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.post(f"/tournaments/{uuid4()}/drafts", json={}, headers=w.headers["lead_a"])
    assert (r.status_code, r.json()["detail"]) == (404, "Tournament not found")


async def test_sysadmin_route_404s_unchanged(client: AsyncClient, db_session: AsyncSession):
    """Texts recorded with the code before the switch to require_tournament_manager."""
    w = await build_world(db_session)
    r = await client.post(f"/tournaments/{uuid4()}/drafts", json={}, headers=w.headers["sys"])
    assert (r.status_code, r.json()["detail"]) == (404, "Tournament not found")
    r = await client.post(
        f"/tournaments/{w.ids['T']}/drafts/{uuid4()}/pairings", json={}, headers=w.headers["sys"]
    )
    assert (r.status_code, r.json()["detail"]) == (404, "Draft not found")


async def test_match_must_belong_to_url_tournament(client: AsyncClient, db_session: AsyncSession):
    """Rule from package 2: a match is only reachable under its own tournament."""
    w = await build_world(db_session)
    t_b = await _add_tournament(db_session, "TB", w.ids["B"], "WORLDTB1")
    other = User(username="gegner", password_hash="x")
    db_session.add(other)
    await db_session.flush()
    tp_player = TournamentPlayer(tournament_id=t_b.id, user_id=uuid.UUID(w.ids["player"]))
    tp_other = TournamentPlayer(tournament_id=t_b.id, user_id=other.id)
    tc = TournamentCube(tournament_id=t_b.id, cube_id=uuid.UUID(w.ids["C"]))
    draft_b = Draft(tournament_id=t_b.id, round_number=1)
    draft_t = Draft(tournament_id=uuid.UUID(w.ids["T"]), round_number=1)
    db_session.add_all([tp_player, tp_other, tc, draft_b, draft_t])
    await db_session.flush()
    pod = Pod(draft_id=draft_b.id, tournament_cube_id=tc.id, pod_number=1, pod_size=2)
    db_session.add(pod)
    await db_session.flush()
    match = Match(pod_id=pod.id, swiss_round=1, player1_id=tp_player.id, player2_id=tp_other.id)
    db_session.add(match)
    await db_session.commit()
    match_id, t_id, draft_t_id = match.id, w.ids["T"], draft_t.id

    base = f"/tournaments/{t_id}/drafts/{draft_t_id}/matches/{match_id}"
    score = {"player1_wins": 2, "player2_wins": 0}
    r = await client.post(f"{base}/resolve", json=score, headers=w.headers["lead_a"])
    assert (r.status_code, r.json()["detail"]) == (404, "Match not found")
    r = await client.post(f"{base}/report", json=score, headers=w.headers["player"])
    assert (r.status_code, r.json()["detail"]) == (404, "Match not found")

    db_session.expire_all()
    stored = await db_session.get(Match, match_id)
    assert (stored.reported, stored.player1_wins, stored.p1_reported_p1_wins) == (False, 0, None)
