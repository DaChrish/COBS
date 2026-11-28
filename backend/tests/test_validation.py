import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.jwt import hash_password
from cobs.models.user import User
from tests.conftest import PW

pytestmark = pytest.mark.asyncio


def _h(resp) -> dict:
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _add_legacy_user(db: AsyncSession, username: str, password: str) -> None:
    """Insert a user directly, bypassing the API rules (pre-existing account)."""
    db.add(User(username=username, password_hash=hash_password(password)))
    await db.commit()


async def _join_code(client: AsyncClient) -> str:
    admin = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    t = await client.post("/tournaments", json={"name": "T"}, headers=_h(admin))
    return t.json()["join_code"]


class TestAuthValidation:
    async def test_register_trims_username(self, client: AsyncClient):
        r = await client.post("/auth/register", json={"username": "  Max  ", "password": PW})
        assert r.status_code == 201
        me = await client.get("/auth/me", headers=_h(r))
        assert me.json()["username"] == "Max"

    async def test_register_trimmed_duplicate_is_conflict(self, client: AsyncClient):
        await client.post("/auth/register", json={"username": "Max", "password": PW})
        r = await client.post("/auth/register", json={"username": "Max ", "password": PW})
        assert r.status_code == 409

    @pytest.mark.parametrize("name", ["", "   ", "x" * 51])
    async def test_register_rejects_bad_username(self, client: AsyncClient, name):
        r = await client.post("/auth/register", json={"username": name, "password": PW})
        assert r.status_code == 422
        assert isinstance(r.json()["detail"], str)

    @pytest.mark.parametrize("pw", ["", "1234567"])
    async def test_register_rejects_short_password(self, client: AsyncClient, pw):
        r = await client.post("/auth/register", json={"username": "Max", "password": pw})
        assert r.status_code == 422
        assert "password" in r.json()["detail"]

    async def test_register_errors_joined_into_one_string(self, client: AsyncClient):
        r = await client.post("/auth/register", json={"username": "", "password": "x"})
        assert r.status_code == 422
        detail = r.json()["detail"]
        assert isinstance(detail, str)
        assert detail.startswith("username: ")
        assert "; password: " in detail

    async def test_admin_setup_rejects_short_password(self, client: AsyncClient):
        r = await client.post(
            "/auth/admin/setup", json={"username": "admin", "password": "short"}
        )
        assert r.status_code == 422
        assert "password" in r.json()["detail"]

    async def test_login_trims_username(self, client: AsyncClient):
        await client.post("/auth/register", json={"username": "Max", "password": PW})
        r = await client.post("/auth/login", json={"username": " Max ", "password": PW})
        assert r.status_code == 200

    async def test_legacy_user_with_short_password_and_padded_name_can_login(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "pw")
        r = await client.post("/auth/login", json={"username": "Max ", "password": "pw"})
        assert r.status_code == 200

    async def test_join_creates_user_with_trimmed_name(self, client: AsyncClient):
        code = await _join_code(client)
        r = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": "  Max ", "password": PW},
        )
        assert r.status_code == 200
        me = await client.get("/auth/me", headers=_h(r))
        assert me.json()["username"] == "Max"

    async def test_join_new_user_short_password_rejected(self, client: AsyncClient):
        code = await _join_code(client)
        r = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": "Max", "password": "1234567"},
        )
        assert r.status_code == 422
        assert "password" in r.json()["detail"]

    async def test_join_new_user_blank_username_rejected(self, client: AsyncClient):
        code = await _join_code(client)
        r = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": "   ", "password": PW},
        )
        assert r.status_code == 422
        assert "username" in r.json()["detail"]

    async def test_join_existing_user_short_password_still_works(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        await _add_legacy_user(db_session, "Max ", "pw")
        code = await _join_code(client)
        r = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": "Max ", "password": "pw"},
        )
        assert r.status_code == 200
