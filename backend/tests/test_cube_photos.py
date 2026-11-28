import uuid

import pytest
from httpx import AsyncClient

from tests.conftest import PW

pytestmark = pytest.mark.asyncio


async def _setup(client: AsyncClient):
    """Create a test tournament with one drafted pod, photos and results.

    Returns (admin_headers, tournament_id, drafted_cube_id).
    """
    admin = await client.post("/auth/admin/setup", json={"username": "admin", "password": PW})
    ah = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    resp = await client.post("/test/tournament", json={"num_players": 8, "num_cubes": 2, "seed": 42}, headers=ah)
    tid = resp.json()["tournament_id"]
    draft = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    draft_id = draft.json()["id"]
    await client.post(f"/test/tournaments/{tid}/simulate-photos", json={"incomplete": False}, headers=ah)
    drafts_resp = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
    pod = drafts_resp.json()[0]["pods"][0]
    cube_id = pod["cube_id"]
    for p in drafts_resp.json()[0]["pods"]:
        await client.post(
            f"/tournaments/{tid}/drafts/{draft_id}/pods/{p['id']}/pairings",
            json={}, headers=ah,
        )
    await client.post(f"/test/tournaments/{tid}/simulate-results", json={"with_conflicts": False}, headers=ah)
    return ah, tid, cube_id


async def _finish(client: AsyncClient, ah: dict, tid: str):
    await client.patch(f"/tournaments/{tid}", json={"status": "FINISHED"}, headers=ah)


class TestCubePhotosJson:
    async def test_404_before_finished(self, client: AsyncClient):
        ah, tid, cube_id = await _setup(client)
        resp = await client.get(f"/tournaments/{tid}/cubes/{cube_id}/photos")
        assert resp.status_code == 404

    async def test_returns_cube_and_players_when_finished(self, client: AsyncClient):
        ah, tid, cube_id = await _setup(client)
        await _finish(client, ah, tid)
        resp = await client.get(f"/tournaments/{tid}/cubes/{cube_id}/photos")
        assert resp.status_code == 200
        data = resp.json()
        # Cube info present
        assert data["cube"]["id"] == cube_id
        assert isinstance(data["cube"]["name"], str) and data["cube"]["name"]
        # Players grouped, with records and at least some photos overall
        assert isinstance(data["players"], list) and len(data["players"]) > 0
        total_photos = 0
        for pl in data["players"]:
            assert isinstance(pl["username"], str)
            assert isinstance(pl["record"], str)
            for photo in pl["photos"]:
                assert photo["type"] in {"pool", "deck", "checkout"}
                assert photo["url"].startswith("/uploads/")
                total_photos += 1
        assert total_photos > 0

    async def test_public_no_auth_when_finished(self, client: AsyncClient):
        ah, tid, cube_id = await _setup(client)
        await _finish(client, ah, tid)
        # No Authorization header at all.
        resp = await client.get(f"/tournaments/{tid}/cubes/{cube_id}/photos")
        assert resp.status_code == 200

    async def test_unknown_cube_404(self, client: AsyncClient):
        ah, tid, _ = await _setup(client)
        await _finish(client, ah, tid)
        resp = await client.get(f"/tournaments/{tid}/cubes/{uuid.uuid4()}/photos")
        assert resp.status_code == 404


class TestCubePhotosZip:
    async def test_zip_when_finished(self, client: AsyncClient):
        ah, tid, cube_id = await _setup(client)
        await _finish(client, ah, tid)
        resp = await client.get(f"/tournaments/{tid}/cubes/{cube_id}/photos.zip")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/zip"
        assert resp.content[:2] == b"PK"

    async def test_zip_404_before_finished(self, client: AsyncClient):
        ah, tid, cube_id = await _setup(client)
        resp = await client.get(f"/tournaments/{tid}/cubes/{cube_id}/photos.zip")
        assert resp.status_code == 404
