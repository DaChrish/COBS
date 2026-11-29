from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.models.user import User
from tests.conftest import PW
from tests.roles_world import build_world

pytestmark = pytest.mark.asyncio


async def _setup(client: AsyncClient):
    admin = await client.post("/auth/admin/setup", json={"username": "admin", "password": PW})
    ah = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    c1 = await client.post("/cubes", json={"name": "Cube A", "max_players": 8}, headers=ah)
    c2 = await client.post("/cubes", json={"name": "Cube B"}, headers=ah)
    t = await client.post("/tournaments", json={"name": "Test"}, headers=ah)
    return ah, t.json()["id"], c1.json()["id"], c2.json()["id"]


class TestTournamentCubes:
    async def test_add_cube(self, client: AsyncClient):
        ah, tid, cid1, _ = await _setup(client)
        resp = await client.post(f"/tournaments/{tid}/cubes", json={"cube_id": cid1}, headers=ah)
        assert resp.status_code == 201
        detail = await client.get(f"/tournaments/{tid}", headers=ah)
        assert detail.json()["cube_count"] == 1

    async def test_add_duplicate_fails(self, client: AsyncClient):
        ah, tid, cid1, _ = await _setup(client)
        await client.post(f"/tournaments/{tid}/cubes", json={"cube_id": cid1}, headers=ah)
        resp = await client.post(f"/tournaments/{tid}/cubes", json={"cube_id": cid1}, headers=ah)
        assert resp.status_code == 409

    async def test_remove_cube(self, client: AsyncClient):
        ah, tid, cid1, _ = await _setup(client)
        await client.post(f"/tournaments/{tid}/cubes", json={"cube_id": cid1}, headers=ah)
        resp = await client.delete(f"/tournaments/{tid}/cubes/{cid1}", headers=ah)
        assert resp.status_code == 204
        detail = await client.get(f"/tournaments/{tid}", headers=ah)
        assert detail.json()["cube_count"] == 0

    async def test_add_copies_max_players(self, client: AsyncClient):
        ah, tid, cid1, _ = await _setup(client)
        await client.post(f"/tournaments/{tid}/cubes", json={"cube_id": cid1}, headers=ah)
        detail = await client.get(f"/tournaments/{tid}", headers=ah)
        cube = detail.json()["cubes"][0]
        assert cube["max_players"] == 8


class TestCubeMaxPlayers:
    async def test_create_with_max_players(self, client: AsyncClient):
        admin = await client.post("/auth/admin/setup", json={"username": "admin", "password": PW})
        ah = {"Authorization": f"Bearer {admin.json()['access_token']}"}
        resp = await client.post("/cubes", json={"name": "Small Cube", "max_players": 4}, headers=ah)
        assert resp.status_code == 201
        assert resp.json()["max_players"] == 4

    async def test_update_max_players(self, client: AsyncClient):
        admin = await client.post("/auth/admin/setup", json={"username": "admin", "password": PW})
        ah = {"Authorization": f"Bearer {admin.json()['access_token']}"}
        c = await client.post("/cubes", json={"name": "Flex Cube"}, headers=ah)
        resp = await client.patch(f"/cubes/{c.json()['id']}", json={"max_players": 6}, headers=ah)
        assert resp.status_code == 200
        assert resp.json()["max_players"] == 6


class TestCubeOwner:
    async def test_owner_edits_own_cube(self, client: AsyncClient, db_session: AsyncSession):
        w = await build_world(db_session)
        r = await client.patch(
            f"/cubes/{w.ids['C']}", json={"notes": "Neu"}, headers=w.headers["owner"]
        )
        assert r.status_code == 200
        assert r.json()["notes"] == "Neu"
        assert r.json()["owner"] == {"id": w.ids["owner"], "username": "owner"}

    async def test_owner_cannot_change_owner(self, client: AsyncClient, db_session: AsyncSession):
        w = await build_world(db_session)
        r = await client.patch(
            f"/cubes/{w.ids['C']}", json={"owner_id": w.ids["U"]}, headers=w.headers["owner"]
        )
        assert (r.status_code, r.json()["detail"]) == (
            403, "Nur TOs und Bereichsleitungen ändern den Besitzer"
        )
        cube = (await client.get(f"/cubes/{w.ids['C']}")).json()
        assert cube["owner"]["id"] == w.ids["owner"]

    async def test_owner_cannot_clear_owner(self, client: AsyncClient, db_session: AsyncSession):
        w = await build_world(db_session)
        r = await client.patch(
            f"/cubes/{w.ids['C']}", json={"owner_id": None}, headers=w.headers["owner"]
        )
        assert (r.status_code, r.json()["detail"]) == (
            403, "Nur TOs und Bereichsleitungen ändern den Besitzer"
        )

    async def test_owner_cannot_edit_foreign_cube(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        w = await build_world(db_session)
        other = await client.post("/cubes", json={"name": "Fremd"}, headers=w.headers["to_a"])
        assert other.status_code == 201
        r = await client.patch(
            f"/cubes/{other.json()['id']}", json={"notes": "x"}, headers=w.headers["owner"]
        )
        assert (r.status_code, r.json()["detail"]) == (
            403, "Kein Recht, diesen Cube zu bearbeiten"
        )

    async def test_set_keep_and_clear_owner(self, client: AsyncClient, db_session: AsyncSession):
        w = await build_world(db_session)
        url = f"/cubes/{w.ids['C']}"
        h = w.headers["to_a"]
        r = await client.patch(url, json={"owner_id": w.ids["U"]}, headers=h)
        assert r.status_code == 200
        assert r.json()["owner"] == {"id": w.ids["U"], "username": "nutzer"}
        r = await client.patch(url, json={"notes": "x"}, headers=h)
        assert r.json()["owner"] == {"id": w.ids["U"], "username": "nutzer"}
        r = await client.patch(url, json={"owner_id": None}, headers=h)
        assert r.status_code == 200
        assert r.json()["owner"] is None
        assert (await client.get(url)).json()["owner"] is None

    async def test_owner_on_create(self, client: AsyncClient, db_session: AsyncSession):
        w = await build_world(db_session)
        r = await client.post(
            "/cubes", json={"name": "Mit Besitzer", "owner_id": w.ids["U"]},
            headers=w.headers["to_a"],
        )
        assert r.status_code == 201
        assert r.json()["owner"] == {"id": w.ids["U"], "username": "nutzer"}
        r = await client.post("/cubes", json={"name": "Ohne"}, headers=w.headers["to_a"])
        assert r.json()["owner"] is None

    async def test_owner_must_be_account(self, client: AsyncClient, db_session: AsyncSession):
        w = await build_world(db_session)
        url = f"/cubes/{w.ids['C']}"
        h = w.headers["to_a"]
        r = await client.patch(url, json={"owner_id": w.ids["guest"]}, headers=h)
        assert (r.status_code, r.json()["detail"]) == (400, "Gäste können keine Cubes besitzen")
        r = await client.patch(url, json={"owner_id": str(uuid4())}, headers=h)
        assert (r.status_code, r.json()["detail"]) == (404, "User not found")
        r = await client.post(
            "/cubes", json={"name": "Gastcube", "owner_id": w.ids["guest"]}, headers=h
        )
        assert (r.status_code, r.json()["detail"]) == (400, "Gäste können keine Cubes besitzen")
        r = await client.post(
            "/cubes", json={"name": "Niemandscube", "owner_id": str(uuid4())}, headers=h
        )
        assert (r.status_code, r.json()["detail"]) == (404, "User not found")
        cube = (await client.get(url)).json()
        assert cube["owner"]["id"] == w.ids["owner"]

    async def test_owner_in_list_has_no_real_names(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        w = await build_world(db_session)
        owner = await db_session.get(User, UUID(w.ids["owner"]))
        owner.first_name, owner.last_name = "Vor", "Nach"
        await db_session.commit()
        cubes = (await client.get("/cubes")).json()
        assert set(cubes[0]["owner"]) == {"id", "username"}
        assert "Vor" not in str(cubes) and "Nach" not in str(cubes)
