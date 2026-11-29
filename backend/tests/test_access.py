import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from jose import jwt
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth import permissions
from cobs.auth.dependencies import (
    require_area_lead,
    require_cube_editor,
    require_organizer,
    require_staff,
    require_sysadmin,
    require_tournament_manager,
)
from cobs.auth.jwt import create_access_token, decode_access_token
from cobs.config import settings
from cobs.models.cube import Cube
from cobs.models.tournament import TournamentTeamMember
from cobs.models.user import User
from tests.casual_helpers import admin_headers
from tests.conftest import NAMES, PW
from tests.roles_world import ROLES, build_world

pytestmark = pytest.mark.asyncio


async def _user(db: AsyncSession, user_id: str) -> User:
    return await db.get(User, uuid.UUID(user_id))


async def test_me_for_sysadmin(client: AsyncClient):
    ah = await admin_headers(client)
    me = (await client.get("/auth/me", headers=ah)).json()
    assert (me["is_sysadmin"], me["is_staff"], me["can_create_tournaments"], me["area_roles"]) == (
        True, True, True, []
    )
    assert me["profile_complete"] is False
    assert me["is_admin"] is True
    assert (me["first_name"], me["last_name"]) == (None, None)


async def test_me_reflects_world_roles(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)

    def me(r):
        return client.get("/auth/me", headers=w.headers[r])

    assert (await me("lead_a")).json()["area_roles"] == [
        {"area_id": w.ids["A"], "area_name": "Bereich A", "role": "LEAD"}
    ]
    assert [(await me(r)).json()["is_staff"] for r in ROLES] == [
        True, True, True, True, True, True, False, False, False
    ]
    assert [(await me(r)).json()["can_create_tournaments"] for r in ROLES] == [
        True, True, True, True, False, True, False, False, False
    ]
    guest = (await me("guest")).json()
    assert (guest["is_guest"], guest["profile_complete"], guest["is_sysadmin"]) == (True, True, False)


async def test_me_area_roles_sorted_by_area_name(client: AsyncClient, db_session: AsyncSession):
    from cobs.models.area import AreaRole, AreaRoleType

    w = await build_world(db_session)
    db_session.add(AreaRole(
        area_id=uuid.UUID(w.ids["B"]), user_id=uuid.UUID(w.ids["to_a"]), role=AreaRoleType.TO
    ))
    await db_session.commit()
    me = (await client.get("/auth/me", headers=w.headers["to_a"])).json()
    assert me["area_roles"] == [
        {"area_id": w.ids["A"], "area_name": "Bereich A", "role": "TO"},
        {"area_id": w.ids["B"], "area_name": "Bereich B", "role": "TO"},
    ]


async def test_profile_complete_with_both_names(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    user = await _user(db_session, w.ids["player"])
    user.first_name = "Max"
    await db_session.commit()
    assert (await client.get("/auth/me", headers=w.headers["player"])).json()["profile_complete"] is False
    user.last_name = "Muster"
    await db_session.commit()
    me = (await client.get("/auth/me", headers=w.headers["player"])).json()
    assert (me["profile_complete"], me["first_name"], me["last_name"]) == (True, "Max", "Muster")


@pytest.mark.parametrize("role,expected", [
    ("sys", True), ("lead_a", True), ("lead_b", False), ("to_team", True),
    ("helper", True), ("to_a", False), ("owner", False), ("player", False), ("guest", False),
])
async def test_can_manage_tournament(db_session: AsyncSession, role, expected):
    w = await build_world(db_session)
    user = await _user(db_session, w.ids[role])
    assert await permissions.can_manage_tournament(db_session, user, uuid.UUID(w.ids["T"])) is expected


async def test_can_manage_unknown_tournament_is_none(db_session: AsyncSession):
    w = await build_world(db_session)
    user = await _user(db_session, w.ids["lead_a"])
    assert await permissions.can_manage_tournament(db_session, user, uuid.uuid4()) is None


async def test_can_manage_tournament_guest_is_false_without_query(db_session: AsyncSession):
    w = await build_world(db_session)
    guest = await _user(db_session, w.ids["guest"])
    assert await permissions.can_manage_tournament(db_session, guest, uuid.uuid4()) is False


async def test_managed_tournament_ids(db_session: AsyncSession):
    w = await build_world(db_session)
    t = {uuid.UUID(w.ids["T"])}
    expected = {
        "sys": None, "lead_a": t, "lead_b": set(), "to_team": t, "helper": t,
        "to_a": set(), "owner": set(), "player": set(), "guest": set(),
    }
    for role in ROLES:
        user = await _user(db_session, w.ids[role])
        assert await permissions.managed_tournament_ids(db_session, user) == expected[role], role


async def test_area_checks(db_session: AsyncSession):
    w = await build_world(db_session)
    a = uuid.UUID(w.ids["A"])
    lead = [await permissions.is_area_lead(db_session, await _user(db_session, w.ids[r]), a) for r in ROLES]
    assert lead == [True, True, False, False, False, False, False, False, False]
    create = [
        await permissions.may_create_in_area(db_session, await _user(db_session, w.ids[r]), a)
        for r in ROLES
    ]
    assert create == [True, True, False, True, False, True, False, False, False]


async def test_can_edit_cube(db_session: AsyncSession):
    w = await build_world(db_session)
    cube = await db_session.get(Cube, uuid.UUID(w.ids["C"]))
    edit = [await permissions.can_edit_cube(db_session, await _user(db_session, w.ids[r]), cube) for r in ROLES]
    assert edit == [True, True, True, True, False, True, True, False, False]


async def test_role_removal_applies_to_same_token(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    me = await client.get("/auth/me", headers=w.headers["helper"])
    assert me.json()["is_staff"] is True

    await db_session.execute(
        delete(TournamentTeamMember).where(TournamentTeamMember.user_id == uuid.UUID(w.ids["helper"]))
    )
    await db_session.commit()

    me = await client.get("/auth/me", headers=w.headers["helper"])
    assert (me.status_code, me.json()["is_staff"]) == (200, False)
    helper = await _user(db_session, w.ids["helper"])
    assert await permissions.can_manage_tournament(db_session, helper, uuid.UUID(w.ids["T"])) is False


async def test_tokens_carry_no_admin_claim(client: AsyncClient):
    setup = await client.post("/auth/admin/setup", json={"username": "admin", "password": PW})
    assert "admin" not in decode_access_token(setup.json()["access_token"])
    assert "is_admin" not in setup.json()
    login = await client.post("/auth/login", json={"username": "admin", "password": PW})
    assert "admin" not in decode_access_token(login.json()["access_token"])
    assert "is_admin" not in login.json()


async def test_legacy_admin_claim_is_ignored(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    token = jwt.encode(
        {
            "sub": w.ids["player"],
            "admin": True,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    r = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert (r.json()["username"], r.json()["is_sysadmin"], r.json()["is_staff"]) == ("player", False, False)


async def _impersonate(client: AsyncClient, w, target: str) -> dict:
    r = await client.post(
        "/auth/impersonate", json={"user_id": w.ids[target]}, headers=w.headers["sys"]
    )
    assert r.status_code == 200, r.text
    assert "is_admin" not in r.json()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def test_impersonation_ends_when_sysadmin_role_removed(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    imp_headers = await _impersonate(client, w, "player")
    r = await client.get("/auth/me", headers=imp_headers)
    assert (r.status_code, r.json()["username"]) == (200, "player")

    await db_session.execute(
        update(User).where(User.id == uuid.UUID(w.ids["sys"])).values(is_sysadmin=False)
    )
    await db_session.commit()

    r = await client.get("/auth/me", headers=imp_headers)
    assert (r.status_code, r.json()["detail"]) == (401, "Invalid token")


async def test_impersonation_of_vanished_user_is_invalid(client: AsyncClient, db_session: AsyncSession):
    """No silent fallback to the sysadmin's own rights when the target is gone."""
    w = await build_world(db_session)
    token = create_access_token(w.ids["sys"], impersonating=str(uuid.uuid4()))
    r = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert (r.status_code, r.json()["detail"]) == (401, "Invalid token")


async def test_impersonation_has_target_rights(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    imp_headers = await _impersonate(client, w, "helper")
    me = (await client.get("/auth/me", headers=imp_headers)).json()
    assert (me["username"], me["is_sysadmin"], me["is_staff"], me["can_create_tournaments"]) == (
        "helper", False, True, False
    )


async def test_former_admin_keeps_admin_routes_and_impersonation(client: AsyncClient):
    """The admin from before this package is a sysadmin now and keeps every access."""
    ah = await admin_headers(client)
    created = await client.post(
        "/tournaments", json={"name": "Alt", "max_rounds": 3, "cube_ids": []}, headers=ah
    )
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    assert (await client.get(f"/tournaments/{tid}", headers=ah)).status_code == 200
    assert (await client.get("/tournaments", headers=ah)).status_code == 200

    reg = await client.post("/auth/register", json={"username": "spieler", "password": PW, **NAMES})
    imp = await client.post(
        "/auth/impersonate", json={"user_id": reg.json()["user_id"]}, headers=ah
    )
    assert imp.status_code == 200, imp.text
    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {imp.json()['access_token']}"})
    assert (me.status_code, me.json()["username"]) == (200, "spieler")


async def test_guest_is_never_sysadmin(db_session: AsyncSession):
    user = User(username="g", password_hash="x", is_guest=True, is_sysadmin=True)
    db_session.add(user)
    await db_session.commit()
    assert permissions.is_sysadmin(user) is False
    assert await permissions.is_staff(db_session, user) is False
    assert await permissions.is_organizer(db_session, user) is False
    assert await permissions.managed_tournament_ids(db_session, user) == set()
    assert await permissions.area_roles_of(db_session, user) == {}


# Dependencies, called directly with the resolved user.

async def _deny(coro) -> tuple[int, str]:
    with pytest.raises(HTTPException) as exc:
        await coro
    return exc.value.status_code, exc.value.detail


async def test_require_level_dependencies(db_session: AsyncSession):
    w = await build_world(db_session)
    sys = await _user(db_session, w.ids["sys"])
    helper = await _user(db_session, w.ids["helper"])
    owner = await _user(db_session, w.ids["owner"])
    to_a = await _user(db_session, w.ids["to_a"])

    assert await require_sysadmin(user=sys) is sys
    assert await _deny(require_sysadmin(user=to_a)) == (403, "Nur für Sysadmins")
    assert await require_staff(user=helper, db=db_session) is helper
    assert await _deny(require_staff(user=owner, db=db_session)) == (403, "Kein Zugriff auf die Verwaltung")
    assert await require_organizer(user=to_a, db=db_session) is to_a
    assert await _deny(require_organizer(user=helper, db=db_session)) == (
        403, "Nur für TOs und Bereichsleitungen"
    )


async def test_require_tournament_manager(db_session: AsyncSession):
    w = await build_world(db_session)
    t = uuid.UUID(w.ids["T"])
    sys = await _user(db_session, w.ids["sys"])
    helper = await _user(db_session, w.ids["helper"])
    lead_b = await _user(db_session, w.ids["lead_b"])

    assert await require_tournament_manager(tournament_id=t, user=helper, db=db_session) is helper
    # Sysadmins pass without a lookup, even for unknown ids.
    assert await require_tournament_manager(tournament_id=uuid.uuid4(), user=sys, db=db_session) is sys
    assert await _deny(require_tournament_manager(tournament_id=t, user=lead_b, db=db_session)) == (
        403, "Kein Zugriff auf dieses Turnier"
    )
    assert await _deny(
        require_tournament_manager(tournament_id=uuid.uuid4(), user=lead_b, db=db_session)
    ) == (404, "Tournament not found")


async def test_require_area_lead(db_session: AsyncSession):
    w = await build_world(db_session)
    a = uuid.UUID(w.ids["A"])
    sys = await _user(db_session, w.ids["sys"])
    lead_a = await _user(db_session, w.ids["lead_a"])
    to_a = await _user(db_session, w.ids["to_a"])

    assert await require_area_lead(area_id=a, user=lead_a, db=db_session) is lead_a
    assert await require_area_lead(area_id=uuid.uuid4(), user=sys, db=db_session) is sys
    assert await _deny(require_area_lead(area_id=a, user=to_a, db=db_session)) == (
        403, "Kein Zugriff auf diesen Bereich"
    )
    assert await _deny(require_area_lead(area_id=uuid.uuid4(), user=lead_a, db=db_session)) == (
        404, "Bereich nicht gefunden"
    )


async def test_require_cube_editor(db_session: AsyncSession):
    w = await build_world(db_session)
    c = uuid.UUID(w.ids["C"])
    sys = await _user(db_session, w.ids["sys"])
    owner = await _user(db_session, w.ids["owner"])
    to_a = await _user(db_session, w.ids["to_a"])
    helper = await _user(db_session, w.ids["helper"])

    assert await require_cube_editor(cube_id=c, user=owner, db=db_session) is owner
    assert await require_cube_editor(cube_id=c, user=to_a, db=db_session) is to_a
    assert await require_cube_editor(cube_id=uuid.uuid4(), user=sys, db=db_session) is sys
    assert await _deny(require_cube_editor(cube_id=c, user=helper, db=db_session)) == (
        403, "Kein Recht, diesen Cube zu bearbeiten"
    )
    assert await _deny(require_cube_editor(cube_id=uuid.uuid4(), user=helper, db=db_session)) == (
        404, "Cube not found"
    )


async def test_world_shape(db_session: AsyncSession):
    w = await build_world(db_session)
    guest = await _user(db_session, w.ids["guest"])
    assert (guest.is_guest, str(guest.guest_tournament_id)) == (True, w.ids["T"])
    nutzer = await _user(db_session, w.ids["U"])
    assert nutzer.username == "nutzer"
    team = (await db_session.execute(
        select(TournamentTeamMember.user_id).where(TournamentTeamMember.tournament_id == uuid.UUID(w.ids["T"]))
    )).scalars().all()
    assert {str(u) for u in team} == {w.ids["to_team"], w.ids["helper"]}
