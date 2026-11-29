"""Shared setup for casual-tournament tests."""

from httpx import AsyncClient

from tests.conftest import NAMES, PW


async def admin_headers(client: AsyncClient) -> dict:
    resp = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    if resp.status_code != 201:
        resp = await client.post(
            "/auth/login", json={"username": "admin", "password": PW}
        )
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def make_cube(
    client: AsyncClient, ah: dict, name: str = "Wednesday Cube", max_players: int | None = None
) -> str:
    body: dict = {"name": name}
    if max_players is not None:
        body["max_players"] = max_players
    resp = await client.post("/cubes", json=body, headers=ah)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def make_casual(client: AsyncClient, ah: dict, cube_id: str) -> str:
    resp = await client.post(
        "/tournaments",
        json={"name": "Mittwoch", "is_casual": True, "cube_ids": [cube_id]},
        headers=ah,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def add_account_players(client: AsyncClient, tid: str, n: int) -> list[str]:
    """Join n accounts "Spieler {i}" (password PW) via join code; returns their TP ids."""
    detail = (await client.get(f"/tournaments/{tid}")).json()
    user_ids = []
    for i in range(1, n + 1):
        resp = await client.post(
            "/tournaments/join",
            json={
                "join_code": detail["join_code"],
                "username": f"Spieler {i}",
                "password": PW,
                **NAMES,
            },
        )
        assert resp.status_code == 200, resp.text
        user_ids.append(resp.json()["user_id"])
    players = (await client.get(f"/tournaments/{tid}")).json()["players"]
    tp_by_user = {p["user_id"]: p["id"] for p in players}
    return [tp_by_user[uid] for uid in user_ids]
