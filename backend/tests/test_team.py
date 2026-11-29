"""Tournament team: /tournaments/{tournament_id}/team."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.models.user import User
from tests.roles_world import build_world

pytestmark = pytest.mark.asyncio


def _names(members: list[dict]) -> list[str]:
    return [m["username"] for m in members]


async def test_team_list_add_remove(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    url = f"/tournaments/{w.ids['T']}/team"
    helper = w.headers["helper"]

    r = await client.get(url, headers=helper)
    assert (r.status_code, _names(r.json())) == (200, ["helper", "to_team"])

    r = await client.post(url, json={"user_id": w.ids["U"]}, headers=helper)
    assert (r.status_code, _names(r.json())) == (201, ["helper", "nutzer", "to_team"])
    assert r.json()[1] == {"user_id": w.ids["U"], "username": "nutzer", "first_name": None, "last_name": None}

    r = await client.post(url, json={"user_id": w.ids["U"]}, headers=helper)
    assert (r.status_code, _names(r.json())) == (201, ["helper", "nutzer", "to_team"])

    r = await client.delete(f"{url}/{w.ids['U']}", headers=helper)
    assert (r.status_code, _names(r.json())) == (200, ["helper", "to_team"])


async def test_team_shows_names_and_orders_case_insensitive(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    anna = User(username="Anna", password_hash="x", first_name="Anna", last_name="A")
    db_session.add(anna)
    await db_session.commit()
    url = f"/tournaments/{w.ids['T']}/team"
    r = await client.post(url, json={"user_id": str(anna.id)}, headers=w.headers["helper"])
    assert _names(r.json()) == ["Anna", "helper", "to_team"]
    assert (r.json()[0]["first_name"], r.json()[0]["last_name"]) == ("Anna", "A")


async def test_last_team_member(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    url = f"/tournaments/{w.ids['T']}/team"
    r = await client.delete(f"{url}/{w.ids['helper']}", headers=w.headers["to_team"])
    assert (r.status_code, _names(r.json())) == (200, ["to_team"])
    for role in ("to_team", "sys"):
        r = await client.delete(f"{url}/{w.ids['to_team']}", headers=w.headers[role])
        assert (r.status_code, r.json()["detail"]) == (409, "Team braucht mindestens eine Person")


async def test_not_in_team(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.delete(f"/tournaments/{w.ids['T']}/team/{w.ids['U']}", headers=w.headers["sys"])
    assert (r.status_code, r.json()["detail"]) == (404, "Nicht im Team")


async def test_unknown_user_or_tournament(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.post(
        f"/tournaments/{w.ids['T']}/team", json={"user_id": str(uuid.uuid4())}, headers=w.headers["helper"]
    )
    assert (r.status_code, r.json()["detail"]) == (404, "User not found")
    missing = uuid.uuid4()
    for r in (
        await client.get(f"/tournaments/{missing}/team", headers=w.headers["sys"]),
        await client.post(f"/tournaments/{missing}/team", json={"user_id": w.ids["U"]}, headers=w.headers["sys"]),
        await client.delete(f"/tournaments/{missing}/team/{w.ids['U']}", headers=w.headers["sys"]),
    ):
        assert (r.status_code, r.json()["detail"]) == (404, "Tournament not found")


async def test_guest_not_in_team(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.post(
        f"/tournaments/{w.ids['T']}/team", json={"user_id": w.ids["guest"]}, headers=w.headers["to_team"]
    )
    assert (r.status_code, r.json()["detail"]) == (400, "Gäste können keine Rolle bekommen")


async def test_removed_member_loses_access_with_same_token(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    t = w.ids["T"]
    r = await client.delete(f"/tournaments/{t}/team/{w.ids['helper']}", headers=w.headers["to_team"])
    assert r.status_code == 200
    r = await client.patch(f"/tournaments/{t}", json={"name": "Neu"}, headers=w.headers["helper"])
    assert (r.status_code, r.json()["detail"]) == (403, "Kein Zugriff auf dieses Turnier")
    me = (await client.get("/auth/me", headers=w.headers["helper"])).json()
    assert me["is_staff"] is False


async def test_self_removal_allowed(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.delete(f"/tournaments/{w.ids['T']}/team/{w.ids['helper']}", headers=w.headers["helper"])
    assert (r.status_code, _names(r.json())) == (200, ["to_team"])
