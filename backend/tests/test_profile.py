"""First and last name: required for new accounts, never outside the admin views."""

import io
import re
import secrets
import uuid
import zipfile
import zlib

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.app import create_app
from cobs.auth.jwt import create_access_token, hash_password
from cobs.models.area import Area
from cobs.models.cube import TournamentCube
from cobs.models.draft import Draft, Pod
from cobs.models.photo import DraftPhoto
from cobs.models.tournament import TournamentPlayer
from cobs.models.user import User
from tests.casual_helpers import admin_headers, make_casual, make_cube
from tests.conftest import NAMES, PW

pytestmark = pytest.mark.asyncio

GUEST_DENIED = "Gäste haben nur Zugriff auf ihr Turnier"


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _me(client: AsyncClient, headers: dict) -> dict:
    r = await client.get("/auth/me", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def _tournament(client: AsyncClient, ah: dict) -> str:
    cube = await make_cube(client, ah)
    r = await client.post("/tournaments", json={"name": "Normal", "cube_ids": [cube]}, headers=ah)
    assert r.status_code == 201, r.text
    return r.json()["join_code"]


async def test_register_requires_names(client: AsyncClient):
    r = await client.post("/auth/register", json={"username": "neu", "password": PW})
    assert (r.status_code, r.json()["detail"]) == (
        422, "first_name: Field required; last_name: Field required"
    )
    r = await client.post(
        "/auth/register",
        json={"username": "neu", "password": PW, "first_name": "  ", "last_name": "B"},
    )
    assert r.status_code == 422 and r.json()["detail"].startswith("first_name: ")
    r = await client.post(
        "/auth/register",
        json={"username": "neu", "password": PW, "first_name": "A", "last_name": "B" * 101},
    )
    assert r.status_code == 422 and r.json()["detail"].startswith("last_name: ")


async def test_register_with_names(client: AsyncClient):
    r = await client.post(
        "/auth/register",
        json={"username": "anna", "password": PW, "first_name": " Anna ", "last_name": "Berg"},
    )
    assert r.status_code == 201, r.text
    me = await _me(client, _bearer(r.json()["access_token"]))
    assert (me["first_name"], me["last_name"], me["profile_complete"]) == ("Anna", "Berg", True)


async def test_join_new_account_requires_names(client: AsyncClient):
    ah = await admin_headers(client)
    code = await _tournament(client, ah)
    r = await client.post(
        "/tournaments/join",
        json={"join_code": code, "username": "neu", "password": PW, "first_name": "Vor"},
    )
    assert (r.status_code, r.json()["detail"]) == (422, "last_name: Field required")
    r = await client.post("/auth/login", json={"username": "neu", "password": PW})
    assert r.status_code == 401

    r = await client.post(
        "/tournaments/join", json={"join_code": code, "username": "neu", "password": PW}
    )
    assert (r.status_code, r.json()["detail"]) == (
        422, "first_name: Field required; last_name: Field required"
    )

    r = await client.post(
        "/tournaments/join",
        json={"join_code": code, "username": "neu", "password": PW, **NAMES},
    )
    assert r.status_code == 200, r.text
    me = await _me(client, _bearer(r.json()["access_token"]))
    assert (me["first_name"], me["last_name"]) == ("Vor", "Nach")


async def test_join_existing_account_without_names(client: AsyncClient, db_session: AsyncSession):
    ah = await admin_headers(client)
    code = await _tournament(client, ah)
    db_session.add(User(username="alt", password_hash=hash_password(PW)))
    await db_session.commit()
    r = await client.post(
        "/tournaments/join", json={"join_code": code, "username": "alt", "password": PW}
    )
    assert r.status_code == 200, r.text
    # Names sent for an existing account are ignored.
    r = await client.post(
        "/tournaments/join",
        json={"join_code": code, "username": "alt", "password": PW, **NAMES},
    )
    assert r.status_code == 200, r.text
    me = await _me(client, _bearer(r.json()["access_token"]))
    assert (me["first_name"], me["last_name"], me["profile_complete"]) == (None, None, False)


async def test_join_link_account_requires_names_for_new(
    client: AsyncClient, db_session: AsyncSession
):
    ah = await admin_headers(client)
    tid = await make_casual(client, ah, await make_cube(client, ah))
    token = (await client.get(f"/tournaments/{tid}/join-link", headers=ah)).json()["join_token"]

    r = await client.post(f"/join-links/{token}/account", json={"username": "neu", "password": PW})
    assert (r.status_code, r.json()["detail"]) == (
        422, "first_name: Field required; last_name: Field required"
    )
    r = await client.post("/auth/login", json={"username": "neu", "password": PW})
    assert r.status_code == 401

    r = await client.post(
        f"/join-links/{token}/account", json={"username": "neu", "password": PW, **NAMES}
    )
    assert r.status_code == 200, r.text

    db_session.add(User(username="alt", password_hash=hash_password(PW)))
    await db_session.commit()
    r = await client.post(f"/join-links/{token}/account", json={"username": "alt", "password": PW})
    assert r.status_code == 200, r.text


async def test_admin_setup_without_names(client: AsyncClient):
    r = await client.post("/auth/admin/setup", json={"username": "admin", "password": PW})
    assert r.status_code == 201, r.text
    me = await _me(client, _bearer(r.json()["access_token"]))
    assert me["profile_complete"] is False


async def test_admin_setup_with_names(client: AsyncClient):
    r = await client.post(
        "/auth/admin/setup",
        json={"username": "admin", "password": PW, "first_name": " Ada ", "last_name": "Min"},
    )
    assert r.status_code == 201, r.text
    me = await _me(client, _bearer(r.json()["access_token"]))
    assert (me["first_name"], me["last_name"], me["profile_complete"]) == ("Ada", "Min", True)


async def test_legacy_user_without_names_logs_in(client: AsyncClient, db_session: AsyncSession):
    db_session.add(User(username="alt", password_hash=hash_password(PW)))
    await db_session.commit()
    r = await client.post("/auth/login", json={"username": "alt", "password": PW})
    assert r.status_code == 200, r.text
    me = await _me(client, _bearer(r.json()["access_token"]))
    assert me["profile_complete"] is False


async def test_update_profile(client: AsyncClient, db_session: AsyncSession):
    db_session.add(User(username="alt", password_hash=hash_password(PW)))
    await db_session.commit()
    login = await client.post("/auth/login", json={"username": "alt", "password": PW})
    headers = _bearer(login.json()["access_token"])

    r = await client.put(
        "/auth/profile", json={"first_name": " Max ", "last_name": "Muster"}, headers=headers
    )
    assert r.status_code == 200, r.text
    assert (r.json()["first_name"], r.json()["last_name"]) == ("Max", "Muster")
    assert r.json()["profile_complete"] is True
    me = await _me(client, headers)
    assert (me["first_name"], me["last_name"]) == ("Max", "Muster")

    r = await client.put(
        "/auth/profile", json={"first_name": "", "last_name": "Muster"}, headers=headers
    )
    assert r.status_code == 422 and r.json()["detail"].startswith("first_name: ")
    r = await client.put("/auth/profile", json={"first_name": "Max"}, headers=headers)
    assert (r.status_code, r.json()["detail"]) == (422, "last_name: Field required")
    me = await _me(client, headers)
    assert (me["first_name"], me["last_name"]) == ("Max", "Muster")


async def test_update_profile_requires_login(client: AsyncClient):
    r = await client.put("/auth/profile", json=NAMES)
    assert r.status_code in (401, 403)


async def _guest_headers(client: AsyncClient, db_session: AsyncSession) -> dict:
    ah = await admin_headers(client)
    tid = await make_casual(client, ah, await make_cube(client, ah))
    user = User(
        username="Tom",
        password_hash=hash_password(secrets.token_urlsafe(32)),
        is_guest=True,
        guest_tournament_id=uuid.UUID(tid),
    )
    db_session.add(user)
    await db_session.commit()
    return _bearer(create_access_token(str(user.id)))


async def test_guest_cannot_update_profile(client: AsyncClient, db_session: AsyncSession):
    gh = await _guest_headers(client, db_session)
    r = await client.put("/auth/profile", json=NAMES, headers=gh)
    assert (r.status_code, r.json()["detail"]) == (403, GUEST_DENIED)


async def test_guest_profile_complete(client: AsyncClient, db_session: AsyncSession):
    gh = await _guest_headers(client, db_session)
    me = await _me(client, gh)
    assert (me["first_name"], me["last_name"], me["profile_complete"]) == (None, None, True)


async def test_test_players_have_names(client: AsyncClient, db_session: AsyncSession):
    ah = await admin_headers(client)
    r = await client.post("/test/tournament", json={"num_players": 4, "num_cubes": 1}, headers=ah)
    assert r.status_code == 201, r.text
    users = (
        await db_session.execute(select(User).where(User.username.like("Spieler %")))
    ).scalars().all()
    assert {(u.username, u.first_name, u.last_name) for u in users} == {
        (f"Spieler {i}", "Spieler", str(i)) for i in range(1, 5)
    }


# Admin views that may show real names.
NAME_WHITELIST = {"/auth/me", "/auth/profile", "/users", "/sysadmins", "/users/{user_id}/sysadmin",
                  "/tournaments/{tournament_id}/team", "/areas/{area_id}/members"}
# GET routes without a matching id in the test tournament.
NOT_CALLED = {
    "/cubes/cubecobra/{cubecobra_id}",  # asks CubeCobra over the network
    "/batch-analysis/{analysis_id}/csv",  # simulated players only, no accounts
}


def _pdf_text(data: bytes) -> bytes:
    """The PDF bytes plus every inflated stream (fpdf compresses page content)."""
    parts = [data]
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        try:
            parts.append(zlib.decompress(match.group(1)))
        except zlib.error:
            pass
    return b"".join(parts)


def _zip_entries(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return {
            name: _pdf_text(content) if content[:4] == b"%PDF" else content
            for name in zf.namelist()
            for content in [zf.read(name)]
        }


async def test_real_names_only_in_whitelist(client: AsyncClient, db_session: AsyncSession):
    ah = await admin_headers(client)
    r = await client.post(
        "/test/tournament", json={"num_players": 8, "num_cubes": 2, "seed": 7}, headers=ah
    )
    assert r.status_code == 201, r.text
    tid = r.json()["tournament_id"]
    await db_session.execute(
        update(User)
        .where(User.username.like("Spieler %"))
        .values(first_name="Geheimvorname", last_name="Geheimnachname")
    )
    # The admin is in the team; the counter-check below reads names there.
    await db_session.execute(
        update(User)
        .where(User.username == "admin")
        .values(first_name="Geheimvorname", last_name="Geheimnachname")
    )
    await db_session.commit()

    draft = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    assert draft.status_code == 201, draft.text
    did = draft.json()["id"]
    r = await client.post(
        f"/test/tournaments/{tid}/simulate-photos", json={"incomplete": False}, headers=ah
    )
    assert r.status_code == 200, r.text
    for _ in range(2):
        for pod in draft.json()["pods"]:
            r = await client.post(
                f"/tournaments/{tid}/drafts/{did}/pods/{pod['id']}/pairings", json={}, headers=ah
            )
            assert r.status_code == 201, r.text
        r = await client.post(
            f"/test/tournaments/{tid}/simulate-results", json={"with_conflicts": False},
            headers=ah,
        )
        assert r.status_code == 200, r.text
    join_token = (await client.get(f"/tournaments/{tid}/join-link", headers=ah)).json()[
        "join_token"
    ]
    r = await client.patch(f"/tournaments/{tid}", json={"status": "FINISHED"}, headers=ah)
    assert r.status_code == 200, r.text

    tid_uuid = uuid.UUID(tid)
    # A cube that was drafted, so its gallery and ZIP have photos.
    cube_id = (
        await db_session.execute(
            select(TournamentCube.cube_id)
            .join(Pod, Pod.tournament_cube_id == TournamentCube.id)
            .where(Pod.draft_id == uuid.UUID(did))
        )
    ).scalars().first()
    filename = (
        await db_session.execute(
            select(DraftPhoto.filename).join(Draft).where(Draft.tournament_id == tid_uuid)
        )
    ).scalars().first()
    area_id = (await db_session.execute(select(Area.id))).scalars().first()
    tp_id = (
        await db_session.execute(
            select(TournamentPlayer.id).where(TournamentPlayer.tournament_id == tid_uuid)
        )
    ).scalars().first()
    ids = {
        "tournament_id": tid,
        "draft_id": did,
        "cube_id": str(cube_id),
        "filename": filename,
        "token": join_token,
        "area_id": str(area_id),
        "tp_id": str(tp_id),
    }

    app = create_app()
    templates = {
        r.path
        for r in iter_route_contexts(app.routes)
        if isinstance(r.original_route, APIRoute) and "GET" in r.methods
    }
    called = templates - NAME_WHITELIST - NOT_CALLED
    assert NOT_CALLED <= templates
    assert len(called) >= 30

    leaks = {}
    kinds = set()
    for template in sorted(called):
        url = template.format(**ids)
        resp = await client.get(url, headers=ah)
        assert resp.status_code != 500, (url, resp.text)
        content_type = resp.headers.get("content-type", "")
        if "application/pdf" in content_type:
            kinds.add("pdf")
            body = _pdf_text(resp.content)
            if b"Geheim" in body:
                leaks[url] = "pdf"
            # Positive control: the inflated text is readable.
            assert b"Spieler" in body, url
        elif "application/zip" in content_type:
            kinds.add("zip")
            entries = _zip_entries(resp.content)
            assert entries, url
            bad = [n for n, c in entries.items() if "Geheim" in n or b"Geheim" in c]
            if bad:
                leaks[url] = bad
        else:
            if "json" in content_type:
                kinds.add("json")
            text = resp.text if "image" not in content_type else ""
            if b"Geheim" in resp.content or "first_name" in text or "last_name" in text:
                leaks[url] = text[:300]
    assert not leaks
    assert kinds == {"json", "pdf", "zip"}

    # Counter-check: the admin view does show the names.
    r = await client.get(f"/tournaments/{tid}/team", headers=ah)
    assert r.status_code == 200 and "Geheimvorname" in r.text


@pytest.mark.parametrize("blank", ["", "  "])
async def test_join_existing_account_with_blank_names(
    client: AsyncClient, db_session: AsyncSession, blank: str
):
    ah = await admin_headers(client)
    code = await _tournament(client, ah)
    tid = (await client.get("/tournaments", headers=ah)).json()[0]["id"]
    token = (await client.get(f"/tournaments/{tid}/join-link", headers=ah)).json()["join_token"]
    db_session.add(User(username="alt", password_hash=hash_password(PW)))
    await db_session.commit()
    blanks = {"first_name": blank, "last_name": blank}
    r = await client.post(
        "/tournaments/join",
        json={"join_code": code, "username": "alt", "password": PW, **blanks},
    )
    assert r.status_code == 200, r.text
    r = await client.post(
        f"/join-links/{token}/account", json={"username": "alt", "password": PW, **blanks}
    )
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("blank", ["", "  "])
async def test_join_new_account_with_blank_names(client: AsyncClient, blank: str):
    ah = await admin_headers(client)
    code = await _tournament(client, ah)
    tid = (await client.get("/tournaments", headers=ah)).json()[0]["id"]
    token = (await client.get(f"/tournaments/{tid}/join-link", headers=ah)).json()["join_token"]
    r = await client.post(
        "/tournaments/join",
        json={"join_code": code, "username": "neu", "password": PW,
              "first_name": blank, "last_name": "Nach"},
    )
    assert (r.status_code, r.json()["detail"]) == (422, "first_name: Field required")
    r = await client.post(
        f"/join-links/{token}/account",
        json={"username": "neu", "password": PW, "first_name": "Vor", "last_name": blank},
    )
    assert (r.status_code, r.json()["detail"]) == (422, "last_name: Field required")
    r = await client.post("/auth/login", json={"username": "neu", "password": PW})
    assert r.status_code == 401
