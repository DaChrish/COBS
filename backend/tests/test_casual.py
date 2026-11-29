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
from tests.conftest import PW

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
            "/auth/register", json={"username": "Tom", "password": PW}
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
