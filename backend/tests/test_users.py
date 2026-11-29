"""User search (/users), sysadmin list (/sysadmins) and /users/{user_id}/sysadmin."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth import permissions
from cobs.auth.jwt import create_access_token
from cobs.models.user import User
from tests.roles_world import World, build_world

pytestmark = pytest.mark.asyncio


async def _add_search_people(db: AsyncSession, w: World) -> None:
    db.add_all([
        User(username="maxi", password_hash="x", first_name="Max", last_name="Muster"),
        User(username="Moritz", password_hash="x", first_name="Max", last_name="Moritz"),
        User(
            username="maxgast",
            password_hash="x",
            is_guest=True,
            guest_tournament_id=uuid.UUID(w.ids["T"]),
        ),
    ])
    await db.commit()


async def _raw_search(client: AsyncClient, w: World, role: str, q: str):
    return await client.get("/users", params={"q": q}, headers=w.headers[role])


async def _search(client: AsyncClient, w: World, role: str, q: str) -> list[dict]:
    r = await _raw_search(client, w, role, q)
    assert r.status_code == 200, r.text
    return r.json()


async def test_search_users(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    await _add_search_people(db_session, w)

    assert [u["username"] for u in await _search(client, w, "helper", "max")] == ["maxi", "Moritz"]
    assert [u["username"] for u in await _search(client, w, "helper", " MUST ")] == ["maxi"]
    r = await _raw_search(client, w, "helper", " m ")
    assert r.status_code == 422
    assert r.json()["detail"].startswith("q: ")
    assert (await client.get("/users", headers=w.headers["helper"])).status_code == 422
    # "%" alone is shorter than 2 characters; "%%" checks that it is no wildcard.
    assert await _search(client, w, "helper", "%%") == []
    assert await _search(client, w, "helper", "__") == []
    assert await _search(client, w, "helper", "\\%") == []


async def test_search_matches_wildcards_literally(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    db_session.add_all([
        User(username="a_b", password_hash="x"),
        User(username="axb", password_hash="x"),
        User(username="c%d", password_hash="x"),
    ])
    await db_session.commit()
    assert [u["username"] for u in await _search(client, w, "sys", "a_")] == ["a_b"]
    assert [u["username"] for u in await _search(client, w, "sys", "c%")] == ["c%d"]


async def test_search_hides_real_names_from_helpers(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    await _add_search_people(db_session, w)

    assert [(u["first_name"], u["last_name"]) for u in await _search(client, w, "helper", "max")] == [
        (None, None), (None, None),
    ]
    for role in ("to_a", "lead_a", "sys"):
        hits = await _search(client, w, role, "max")
        assert [(u["first_name"], u["last_name"]) for u in hits] == [
            ("Max", "Muster"), ("Max", "Moritz"),
        ], role


async def test_search_limit_20(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    db_session.add_all([User(username=f"limit{i:02d}", password_hash="x") for i in range(25)])
    await db_session.commit()
    hits = await _search(client, w, "sys", "limit")
    assert [u["username"] for u in hits] == [f"limit{i:02d}" for i in range(20)]


async def test_last_sysadmin_cannot_be_removed(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    sys_id = w.ids["sys"]
    r = await client.put(f"/users/{sys_id}/sysadmin", json={"is_sysadmin": False}, headers=w.headers["sys"])
    assert (r.status_code, r.json()["detail"]) == (409, "Es muss mindestens einen Sysadmin geben")
    assert await permissions.would_remove_last_sysadmin(db_session, uuid.UUID(sys_id)) is True


async def test_second_sysadmin_then_removal(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    u_id = w.ids["U"]
    u_headers = {"Authorization": f"Bearer {create_access_token(u_id)}"}

    r = await client.put(f"/users/{u_id}/sysadmin", json={"is_sysadmin": True}, headers=w.headers["sys"])
    assert r.status_code == 200, r.text
    assert r.json() == {
        "id": u_id, "username": "nutzer", "first_name": None, "last_name": None, "is_sysadmin": True,
    }
    # Granting twice changes nothing.
    r = await client.put(f"/users/{u_id}/sysadmin", json={"is_sysadmin": True}, headers=w.headers["sys"])
    assert (r.status_code, r.json()["is_sysadmin"]) == (200, True)

    r = await client.get("/sysadmins", headers=w.headers["sys"])
    assert [u["username"] for u in r.json()] == ["nutzer", "sys"]

    r = await client.put(f"/users/{w.ids['sys']}/sysadmin", json={"is_sysadmin": False}, headers=w.headers["sys"])
    assert (r.status_code, r.json()["is_sysadmin"]) == (200, False)
    # The former sysadmin's token is denied on the next request.
    r = await client.get("/sysadmins", headers=w.headers["sys"])
    assert (r.status_code, r.json()["detail"]) == (403, "Nur für Sysadmins")

    r = await client.put(f"/users/{u_id}/sysadmin", json={"is_sysadmin": False}, headers=u_headers)
    assert (r.status_code, r.json()["detail"]) == (409, "Es muss mindestens einen Sysadmin geben")
    r = await client.get("/sysadmins", headers=u_headers)
    assert [u["username"] for u in r.json()] == ["nutzer"]


async def test_removing_non_sysadmin_is_noop(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.put(f"/users/{w.ids['U']}/sysadmin", json={"is_sysadmin": False}, headers=w.headers["sys"])
    assert (r.status_code, r.json()["is_sysadmin"]) == (200, False)


async def test_guest_cannot_be_sysadmin(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.put(f"/users/{w.ids['guest']}/sysadmin", json={"is_sysadmin": True}, headers=w.headers["sys"])
    assert (r.status_code, r.json()["detail"]) == (400, "Gäste können keine Rolle bekommen")


async def test_sysadmin_unknown_user(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.put(f"/users/{uuid.uuid4()}/sysadmin", json={"is_sysadmin": True}, headers=w.headers["sys"])
    assert (r.status_code, r.json()["detail"]) == (404, "User not found")
