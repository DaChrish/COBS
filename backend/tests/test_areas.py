"""Areas and area roles: /areas and /areas/{area_id}/members."""

import uuid

import pytest

import cobs.routes.areas
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.jwt import create_access_token
from cobs.logic.areas import get_default_area
from cobs.models.area import AreaRole, AreaRoleType
from cobs.models.user import User
from tests.roles_world import World, build_world

pytestmark = pytest.mark.asyncio


async def _areas(client: AsyncClient, w: World, role: str) -> list[dict]:
    r = await client.get("/areas", headers=w.headers[role])
    assert r.status_code == 200, r.text
    return r.json()


async def test_sysadmin_creates_renames_deletes_area(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    sys = w.headers["sys"]

    r = await client.post("/areas", json={"name": "  Bereich C "}, headers=sys)
    assert r.status_code == 201, r.text
    created = r.json()
    assert (created["name"], created["is_default"], created["tournament_count"], created["my_role"]) == (
        "Bereich C", False, 0, None
    )

    r = await client.patch(f"/areas/{created['id']}", json={"name": "Bereich D"}, headers=sys)
    assert (r.status_code, r.json()["name"]) == (200, "Bereich D")

    r = await client.delete(f"/areas/{created['id']}", headers=sys)
    assert r.status_code == 204
    assert [a["name"] for a in await _areas(client, w, "sys")] == ["Bereich A", "Bereich B"]


async def test_area_name_validation(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.post("/areas", json={"name": "   "}, headers=w.headers["sys"])
    assert r.status_code == 422
    assert r.json()["detail"].startswith("name: ")
    r = await client.post("/areas", json={"name": "x" * 101}, headers=w.headers["sys"])
    assert r.status_code == 422


async def test_duplicate_area_name(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    sys = w.headers["sys"]
    r = await client.post("/areas", json={"name": "bereich a"}, headers=sys)
    assert (r.status_code, r.json()["detail"]) == (409, "Bereich gibt es schon")

    r = await client.patch(f"/areas/{w.ids['B']}", json={"name": "BEREICH A"}, headers=sys)
    assert (r.status_code, r.json()["detail"]) == (409, "Bereich gibt es schon")

    # Changing only the case of the own name is not a duplicate.
    r = await client.patch(f"/areas/{w.ids['A']}", json={"name": "bereich a"}, headers=sys)
    assert (r.status_code, r.json()["name"]) == (200, "bereich a")


async def test_unknown_area(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    sys = w.headers["sys"]
    missing = uuid.uuid4()
    rs = [
        await client.patch(f"/areas/{missing}", json={"name": "X"}, headers=sys),
        await client.delete(f"/areas/{missing}", headers=sys),
        await client.get(f"/areas/{missing}/members", headers=sys),
        await client.put(f"/areas/{missing}/members/{w.ids['U']}", json={"role": "TO"}, headers=sys),
        await client.delete(f"/areas/{missing}/members/{w.ids['U']}", headers=sys),
    ]
    assert [(r.status_code, r.json()["detail"]) for r in rs] == [(404, "Bereich nicht gefunden")] * 5


async def test_default_area_undeletable(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    default = await get_default_area(db_session)
    await db_session.commit()
    r = await client.delete(f"/areas/{default.id}", headers=w.headers["sys"])
    assert (r.status_code, r.json()["detail"]) == (409, "Standard-Bereich kann nicht gelöscht werden")
    # Renaming the default area is allowed.
    r = await client.patch(f"/areas/{default.id}", json={"name": "Allgemein"}, headers=w.headers["sys"])
    assert (r.status_code, r.json()["is_default"]) == (200, True)


async def test_area_with_tournaments_undeletable(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.delete(f"/areas/{w.ids['A']}", headers=w.headers["sys"])
    assert (r.status_code, r.json()["detail"]) == (409, "Bereich hat noch Turniere")


async def test_delete_area_removes_roles(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.delete(f"/areas/{w.ids['B']}", headers=w.headers["sys"])
    assert r.status_code == 204
    rows = await db_session.scalars(
        select(AreaRole).where(AreaRole.user_id == uuid.UUID(w.ids["lead_b"]))
    )
    assert rows.all() == []


async def test_list_areas_filtered(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    sys_areas = await _areas(client, w, "sys")
    assert [a["name"] for a in sys_areas] == ["Bereich A", "Bereich B"]
    assert [(a["tournament_count"], a["my_role"]) for a in sys_areas] == [(1, None), (0, None)]
    assert [(a["name"], a["my_role"]) for a in await _areas(client, w, "to_a")] == [("Bereich A", "TO")]
    assert [(a["name"], a["my_role"]) for a in await _areas(client, w, "lead_b")] == [
        ("Bereich B", "LEAD")
    ]
    assert await _areas(client, w, "helper") == []


async def test_lead_appoints_and_removes_to(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    lead = w.headers["lead_a"]
    u_headers = {"Authorization": f"Bearer {create_access_token(w.ids['U'])}"}

    r = await client.put(f"/areas/{w.ids['A']}/members/{w.ids['U']}", json={"role": "TO"}, headers=lead)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "user_id": w.ids["U"], "username": "nutzer", "first_name": None, "last_name": None, "role": "TO",
    }
    assert (await client.get("/auth/me", headers=u_headers)).json()["can_create_tournaments"] is True

    r = await client.delete(f"/areas/{w.ids['A']}/members/{w.ids['U']}", headers=lead)
    assert r.status_code == 204
    me = (await client.get("/auth/me", headers=u_headers)).json()
    assert (me["can_create_tournaments"], me["area_roles"]) == (False, [])


async def test_lead_cannot_touch_leads(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    lead = w.headers["lead_a"]
    area = w.ids["A"]
    rs = [
        await client.put(f"/areas/{area}/members/{w.ids['U']}", json={"role": "LEAD"}, headers=lead),
        await client.delete(f"/areas/{area}/members/{w.ids['lead_a']}", headers=lead),
        # Demoting a lead to TO also needs a sysadmin.
        await client.put(f"/areas/{area}/members/{w.ids['lead_a']}", json={"role": "TO"}, headers=lead),
    ]
    assert all(
        (r.status_code, r.json()["detail"]) == (403, "Nur Sysadmins ernennen Bereichsleitungen") for r in rs
    )


async def test_lead_overwrites_to(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.put(
        f"/areas/{w.ids['A']}/members/{w.ids['to_a']}", json={"role": "LEAD"}, headers=w.headers["sys"]
    )
    assert (r.status_code, r.json()["role"]) == (200, "LEAD")
    rows = (
        await db_session.scalars(
            select(AreaRole).where(
                AreaRole.user_id == uuid.UUID(w.ids["to_a"]),
                AreaRole.area_id == uuid.UUID(w.ids["A"]),
            )
        )
    ).all()
    assert [row.role for row in rows] == [AreaRoleType.LEAD]


async def test_guest_gets_no_role(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    for role in ("sys", "lead_a"):
        r = await client.put(
            f"/areas/{w.ids['A']}/members/{w.ids['guest']}", json={"role": "TO"}, headers=w.headers[role]
        )
        assert (r.status_code, r.json()["detail"]) == (400, "Gäste können keine Rolle bekommen")


async def test_unknown_user_gets_no_role(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.put(
        f"/areas/{w.ids['A']}/members/{uuid.uuid4()}", json={"role": "TO"}, headers=w.headers["lead_a"]
    )
    assert (r.status_code, r.json()["detail"]) == (404, "User not found")


async def test_remove_missing_role(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    r = await client.delete(f"/areas/{w.ids['A']}/members/{w.ids['U']}", headers=w.headers["lead_a"])
    assert (r.status_code, r.json()["detail"]) == (404, "Keine Rolle in diesem Bereich")


async def test_members_order(client: AsyncClient, db_session: AsyncSession):
    w = await build_world(db_session)
    # A second lead whose name sorts between the TOs; a capital letter checks case.
    zed = User(username="Zed", password_hash="x", first_name="Zed", last_name="Z")
    db_session.add(zed)
    await db_session.flush()
    db_session.add(AreaRole(area_id=uuid.UUID(w.ids["A"]), user_id=zed.id, role=AreaRoleType.LEAD))
    await db_session.commit()

    r = await client.get(f"/areas/{w.ids['A']}/members", headers=w.headers["lead_a"])
    assert r.status_code == 200
    assert [(m["username"], m["role"]) for m in r.json()] == [
        ("lead_a", "LEAD"), ("Zed", "LEAD"), ("to_a", "TO"), ("to_team", "TO"),
    ]
    assert r.json()[1]["first_name"] == "Zed"



async def test_concurrent_same_area_name_gives_409(
    client: AsyncClient, db_session: AsyncSession, monkeypatch
):
    # Simulates a second request that passed the name check before the first
    # committed: the unique constraint fires on commit.
    async def name_check_passes(*args, **kwargs):
        return None

    monkeypatch.setattr(cobs.routes.areas, "_check_name_free", name_check_passes)
    w = await build_world(db_session)
    r = await client.post("/areas", json={"name": "Bereich A"}, headers=w.headers["sys"])
    assert (r.status_code, r.json()["detail"]) == (409, "Bereich gibt es schon")
    r = await client.patch(f"/areas/{w.ids['B']}", json={"name": "Bereich A"}, headers=w.headers["sys"])
    assert (r.status_code, r.json()["detail"]) == (409, "Bereich gibt es schon")


async def test_concurrent_role_insert_overwrites(
    client: AsyncClient, db_session: AsyncSession, monkeypatch
):
    # The first lookup misses the row a concurrent request just inserted; the
    # insert then hits the unique constraint and the route overwrites that row.
    original = cobs.routes.areas._role_row
    calls = []

    async def first_lookup_misses(db, area_id, user_id):
        calls.append(1)
        return None if len(calls) == 1 else await original(db, area_id, user_id)

    monkeypatch.setattr(cobs.routes.areas, "_role_row", first_lookup_misses)
    w = await build_world(db_session)
    r = await client.put(
        f"/areas/{w.ids['A']}/members/{w.ids['to_a']}", json={"role": "LEAD"}, headers=w.headers["sys"]
    )
    assert (r.status_code, r.json()["role"]) == (200, "LEAD")
    assert len(calls) == 2
    db_session.expire_all()
    rows = (
        await db_session.scalars(
            select(AreaRole).where(
                AreaRole.user_id == uuid.UUID(w.ids["to_a"]),
                AreaRole.area_id == uuid.UUID(w.ids["A"]),
            )
        )
    ).all()
    assert [row.role for row in rows] == [AreaRoleType.LEAD]


async def test_concurrent_role_insert_keeps_lead_rule(
    client: AsyncClient, db_session: AsyncSession, monkeypatch
):
    original = cobs.routes.areas._role_row
    calls = []

    async def first_lookup_misses(db, area_id, user_id):
        calls.append(1)
        return None if len(calls) == 1 else await original(db, area_id, user_id)

    monkeypatch.setattr(cobs.routes.areas, "_role_row", first_lookup_misses)
    w = await build_world(db_session)
    # lead_a tries to turn the lead lead_a into a TO; the retry sees the LEAD row.
    r = await client.put(
        f"/areas/{w.ids['A']}/members/{w.ids['lead_a']}", json={"role": "TO"}, headers=w.headers["lead_a"]
    )
    assert (r.status_code, r.json()["detail"]) == (403, "Nur Sysadmins ernennen Bereichsleitungen")
