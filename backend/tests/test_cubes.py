import pytest
from httpx import AsyncClient

from tests.conftest import NAMES, PW

pytestmark = pytest.mark.asyncio


async def _admin_token(client: AsyncClient) -> str:
    resp = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    return resp.json()["access_token"]


async def _auth(client: AsyncClient, token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_create_cube(client: AsyncClient):
    token = await _admin_token(client)
    resp = await client.post(
        "/cubes",
        json={"name": "Vintage Cube", "description": "Power 9 included"},
        headers=await _auth(client, token),
    )
    assert resp.status_code == 201
    assert resp.json()["name"] == "Vintage Cube"


async def test_create_cube_duplicate_name(client: AsyncClient):
    token = await _admin_token(client)
    headers = await _auth(client, token)
    await client.post("/cubes", json={"name": "Cube A"}, headers=headers)
    resp = await client.post("/cubes", json={"name": "Cube A"}, headers=headers)
    assert resp.status_code == 409


async def test_list_cubes(client: AsyncClient):
    token = await _admin_token(client)
    headers = await _auth(client, token)
    await client.post("/cubes", json={"name": "Cube 1"}, headers=headers)
    await client.post("/cubes", json={"name": "Cube 2"}, headers=headers)

    resp = await client.get("/cubes")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


async def test_update_cube(client: AsyncClient):
    token = await _admin_token(client)
    headers = await _auth(client, token)
    create_resp = await client.post(
        "/cubes", json={"name": "Old Name"}, headers=headers
    )
    cube_id = create_resp.json()["id"]

    resp = await client.patch(
        f"/cubes/{cube_id}", json={"name": "New Name"}, headers=headers
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "New Name"


async def test_delete_cube(client: AsyncClient):
    token = await _admin_token(client)
    headers = await _auth(client, token)
    create_resp = await client.post(
        "/cubes", json={"name": "Doomed"}, headers=headers
    )
    cube_id = create_resp.json()["id"]

    resp = await client.delete(f"/cubes/{cube_id}", headers=headers)
    assert resp.status_code == 204

    resp = await client.get(f"/cubes/{cube_id}")
    assert resp.status_code == 404


async def test_create_cube_requires_admin(client: AsyncClient):
    player_resp = await client.post(
        "/auth/register", json={"username": "player", "password": PW, **NAMES}
    )
    token = player_resp.json()["access_token"]
    resp = await client.post(
        "/cubes",
        json={"name": "Sneaky"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


async def test_create_cube_with_notes(client: AsyncClient):
    token = await _admin_token(client)
    resp = await client.post(
        "/cubes",
        json={"name": "Vintage Cube", "notes": "**Power 9** included"},
        headers=await _auth(client, token),
    )
    assert resp.status_code == 201
    assert resp.json()["notes"] == "**Power 9** included"


async def test_update_cube_notes(client: AsyncClient):
    token = await _admin_token(client)
    headers = await _auth(client, token)
    create_resp = await client.post(
        "/cubes", json={"name": "Notable"}, headers=headers
    )
    cube_id = create_resp.json()["id"]
    assert create_resp.json()["notes"] == ""

    resp = await client.patch(
        f"/cubes/{cube_id}",
        json={"notes": "Cool cube\n\n- Fast\n- Fun"},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["notes"] == "Cool cube\n\n- Fast\n- Fun"


async def test_update_cube_notes_does_not_touch_name(client: AsyncClient):
    token = await _admin_token(client)
    headers = await _auth(client, token)
    create_resp = await client.post(
        "/cubes", json={"name": "Original"}, headers=headers
    )
    cube_id = create_resp.json()["id"]

    resp = await client.patch(
        f"/cubes/{cube_id}", json={"notes": "just notes"}, headers=headers
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Original"
    assert resp.json()["notes"] == "just notes"


async def _seed_search_cubes(db_session) -> dict[str, str]:
    """"Vintage Cube" (artist "Rebecca"), "Pauper" owned by "maxi", "50% Cube"."""
    from cobs.models.cube import Cube
    from cobs.models.user import User

    maxi = User(username="maxi", password_hash="x")
    other = User(username="other", password_hash="x")
    db_session.add_all([maxi, other])
    await db_session.flush()
    db_session.add_all([
        Cube(name="Vintage Cube", artist="Rebecca"),
        Cube(name="Pauper", owner_id=maxi.id),
        Cube(name="50% Cube", owner_id=other.id),
    ])
    await db_session.commit()
    return {"maxi": str(maxi.id), "other": str(other.id)}


async def _names(client: AsyncClient, **params) -> list[str]:
    resp = await client.get("/cubes", params=params)
    assert resp.status_code == 200
    return [c["name"] for c in resp.json()]


async def test_search_by_name_artist_owner(client: AsyncClient, db_session):
    await _seed_search_cubes(db_session)
    assert await _names(client, q="vin") == ["Vintage Cube"]
    assert await _names(client, q="REBEC") == ["Vintage Cube"]
    assert await _names(client, q="max") == ["Pauper"]
    assert await _names(client, q="  pauper  ") == ["Pauper"]
    assert len(await _names(client, q="")) == 3
    assert len(await _names(client, q="   ")) == 3
    assert len(await _names(client)) == 3


async def test_search_treats_wildcards_literally(client: AsyncClient, db_session):
    await _seed_search_cubes(db_session)
    assert await _names(client, q="%") == ["50% Cube"]
    assert await _names(client, q="_") == []


async def test_filter_by_owner(client: AsyncClient, db_session):
    ids = await _seed_search_cubes(db_session)
    assert await _names(client, owner_id=ids["maxi"]) == ["Pauper"]
    assert await _names(client, owner_id=ids["maxi"], q="vin") == []
    assert await _names(client, owner_id=ids["other"], q="cube") == ["50% Cube"]
