import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from cobs.logic.areas import get_default_area
from cobs.models.area import Area, AreaRole, AreaRoleType
from cobs.models.tournament import Tournament, TournamentTeamMember
from cobs.models.user import User
from tests.conftest import PW

pytestmark = pytest.mark.asyncio


async def _user(db_session, username: str = "u1") -> User:
    user = User(username=username, password_hash="x")
    db_session.add(user)
    await db_session.flush()
    return user


async def _tournament(db_session, name: str = "T") -> Tournament:
    area = await get_default_area(db_session)
    t = Tournament(name=name, join_code=uuid.uuid4().hex[:8].upper(), area_id=area.id)
    db_session.add(t)
    await db_session.flush()
    return t


async def test_default_area_is_created_once(db_session):
    a1 = await get_default_area(db_session)
    a2 = await get_default_area(db_session)
    assert a1.id == a2.id and a1.name == "Standard" and a1.is_default
    assert await db_session.scalar(select(func.count()).select_from(Area)) == 1


async def test_only_one_default_area(db_session):
    await get_default_area(db_session)
    db_session.add(Area(name="Zweiter", is_default=True))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_second_non_default_area_allowed(db_session):
    db_session.add(Area(name="A", is_default=False))
    db_session.add(Area(name="B", is_default=False))
    await db_session.flush()
    assert await db_session.scalar(select(func.count()).select_from(Area)) == 2


async def test_tournament_requires_area(db_session):
    db_session.add(Tournament(name="T", join_code="ABCD1234", area_id=None))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_area_role_unique_per_area_and_user(db_session):
    area = await get_default_area(db_session)
    user = await _user(db_session)
    db_session.add(AreaRole(area_id=area.id, user_id=user.id, role=AreaRoleType.TO))
    await db_session.flush()
    db_session.add(AreaRole(area_id=area.id, user_id=user.id, role=AreaRoleType.LEAD))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_team_member_unique(db_session):
    t = await _tournament(db_session)
    user = await _user(db_session)
    db_session.add(TournamentTeamMember(tournament_id=t.id, user_id=user.id))
    await db_session.flush()
    db_session.add(TournamentTeamMember(tournament_id=t.id, user_id=user.id))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_new_tournament_lands_in_default_area(client: AsyncClient, db_session):
    setup = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    headers = {"Authorization": f"Bearer {setup.json()['access_token']}"}
    resp = await client.post("/tournaments", json={"name": "T"}, headers=headers)
    assert resp.status_code == 201
    tid = resp.json()["id"]

    t = await db_session.get(Tournament, uuid.UUID(tid))
    assert t.area_id == (await get_default_area(db_session)).id


async def test_test_tournament_lands_in_default_area(client: AsyncClient, db_session):
    setup = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    headers = {"Authorization": f"Bearer {setup.json()['access_token']}"}
    resp = await client.post(
        "/test/tournament", json={"num_players": 2, "num_cubes": 1}, headers=headers
    )
    assert resp.status_code == 201

    t = await db_session.get(Tournament, uuid.UUID(resp.json()["tournament_id"]))
    assert t.area_id == (await get_default_area(db_session)).id


async def test_setup_admin_is_sysadmin(client: AsyncClient, db_session):
    setup = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    assert setup.status_code == 201

    user = await db_session.scalar(select(User).where(User.username == "admin"))
    assert user.is_sysadmin is True

    headers = {"Authorization": f"Bearer {setup.json()['access_token']}"}
    me = await client.get("/auth/me", headers=headers)
    assert me.json()["is_sysadmin"] is True
    assert "is_admin" not in me.json()

    login = await client.post(
        "/auth/login", json={"username": "admin", "password": PW}
    )
    login_me = await client.get(
        "/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"}
    )
    assert login_me.json()["is_sysadmin"] is True
