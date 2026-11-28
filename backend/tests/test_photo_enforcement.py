import io
import os

import pytest
from httpx import AsyncClient
from PIL import Image

from cobs.config import Settings, settings
from tests.conftest import PW

pytestmark = pytest.mark.asyncio


async def _setup_draft(client: AsyncClient):
    """Create test tournament with draft. Returns (headers, tournament_id, draft_id)."""
    admin = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    ah = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    resp = await client.post(
        "/test/tournament",
        json={"num_players": 4, "num_cubes": 2, "seed": 42},
        headers=ah,
    )
    tid = resp.json()["tournament_id"]
    draft_resp = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    draft_id = draft_resp.json()["id"]
    return ah, tid, draft_id


class TestPhotoStatus:
    async def test_returns_status_for_all_players(self, client: AsyncClient):
        ah, tid, draft_id = await _setup_draft(client)
        resp = await client.get(
            f"/tournaments/{tid}/drafts/{draft_id}/photos/status", headers=ah,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_players"] == 4
        assert data["pool_deck_ready"] == 0
        assert data["returned_ready"] == 0
        assert len(data["players"]) == 4
        for p in data["players"]:
            assert p["pool"] == []
            assert p["deck"] == []
            assert p["returned"] == []

    async def test_status_reflects_uploaded_photos(self, client: AsyncClient):
        ah, tid, draft_id = await _setup_draft(client)
        await client.post(
            f"/test/tournaments/{tid}/simulate-photos",
            json={"incomplete": False}, headers=ah,
        )
        resp = await client.get(
            f"/tournaments/{tid}/drafts/{draft_id}/photos/status", headers=ah,
        )
        data = resp.json()
        assert data["pool_deck_ready"] == 4
        assert data["returned_ready"] == 4
        for p in data["players"]:
            assert len(p["pool"]) >= 1
            assert p["pool"][0]["url"].startswith("/uploads/")


class TestPairingsPhotoEnforcement:
    async def test_pairings_blocked_without_photos(self, client: AsyncClient):
        ah, tid, draft_id = await _setup_draft(client)
        drafts = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
        pod_id = drafts.json()[0]["pods"][0]["id"]
        resp = await client.post(
            f"/tournaments/{tid}/drafts/{draft_id}/pods/{pod_id}/pairings", headers=ah,
        )
        assert resp.status_code == 400
        assert "photo" in resp.json()["detail"].lower()

    async def test_pairings_allowed_with_photos(self, client: AsyncClient):
        ah, tid, draft_id = await _setup_draft(client)
        await client.post(
            f"/test/tournaments/{tid}/simulate-photos",
            json={"incomplete": False}, headers=ah,
        )
        drafts = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
        pod_id = drafts.json()[0]["pods"][0]["id"]
        resp = await client.post(
            f"/tournaments/{tid}/drafts/{draft_id}/pods/{pod_id}/pairings", headers=ah,
        )
        assert resp.status_code == 201

    async def test_pairings_override_skips_check(self, client: AsyncClient):
        ah, tid, draft_id = await _setup_draft(client)
        drafts = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
        pod_id = drafts.json()[0]["pods"][0]["id"]
        resp = await client.post(
            f"/tournaments/{tid}/drafts/{draft_id}/pods/{pod_id}/pairings",
            json={"skip_photo_check": True}, headers=ah,
        )
        assert resp.status_code == 201


async def _complete_draft_round(client: AsyncClient, ah: dict, tid: str, draft_id: str):
    """Generate pairings per pod and simulate results for one swiss round."""
    drafts_resp = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
    draft = next(d for d in drafts_resp.json() if d["id"] == draft_id)
    for pod in draft["pods"]:
        await client.post(
            f"/tournaments/{tid}/drafts/{draft_id}/pods/{pod['id']}/pairings",
            json={"skip_photo_check": True}, headers=ah,
        )
    await client.post(
        f"/test/tournaments/{tid}/simulate-results",
        json={"with_conflicts": False},
        headers=ah,
    )


class TestDraftPhotoEnforcement:
    async def test_second_draft_blocked_without_returned(self, client: AsyncClient):
        ah, tid, draft_id = await _setup_draft(client)
        await _complete_draft_round(client, ah, tid, draft_id)

        resp = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert resp.status_code == 400
        assert "returned" in resp.json()["detail"].lower()

    async def test_second_draft_allowed_with_returned(self, client: AsyncClient):
        ah, tid, draft_id = await _setup_draft(client)
        await _complete_draft_round(client, ah, tid, draft_id)

        await client.post(
            f"/test/tournaments/{tid}/simulate-photos",
            json={"incomplete": False}, headers=ah,
        )

        resp = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert resp.status_code == 201

    async def test_second_draft_override(self, client: AsyncClient):
        ah, tid, draft_id = await _setup_draft(client)
        await _complete_draft_round(client, ah, tid, draft_id)

        resp = await client.post(
            f"/tournaments/{tid}/drafts",
            json={"skip_photo_check": True}, headers=ah,
        )
        assert resp.status_code == 201

    async def test_first_draft_not_blocked(self, client: AsyncClient):
        admin = await client.post(
            "/auth/admin/setup", json={"username": "admin", "password": PW}
        )
        ah = {"Authorization": f"Bearer {admin.json()['access_token']}"}
        resp = await client.post(
            "/test/tournament",
            json={"num_players": 4, "num_cubes": 2, "seed": 99}, headers=ah,
        )
        tid = resp.json()["tournament_id"]

        resp = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert resp.status_code == 201


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), color="blue").save(buf, format="JPEG")
    return buf.getvalue()


async def _login(client: AsyncClient, username: str) -> dict:
    r = await client.post("/auth/login", json={"username": username, "password": "test"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _reach_swiss_round_3(client: AsyncClient) -> tuple[str, dict, dict]:
    """Play rounds 1 and 2 of the first pod via player reports, then pair round 3.

    Returns (draft base path, a non-bye round-3 match, its player1 headers).
    """
    ah, tid, draft_id = await _setup_draft(client)
    drafts = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
    pod_id = drafts.json()[0]["pods"][0]["id"]
    base = f"/tournaments/{tid}/drafts/{draft_id}"

    # Swiss rounds 1 and 2: both players report 2-0 through the real endpoint.
    for rnd in (1, 2):
        pairings = await client.post(
            f"{base}/pods/{pod_id}/pairings",
            json={"skip_photo_check": True}, headers=ah,
        )
        assert pairings.status_code == 201
        for m in pairings.json():
            if m["is_bye"] or m["swiss_round"] != rnd:
                continue
            for username in (m["player1_username"], m["player2_username"]):
                r = await client.post(
                    f"{base}/matches/{m['id']}/report",
                    json={"player1_wins": 2, "player2_wins": 0},
                    headers=await _login(client, username),
                )
                assert r.status_code == 200

    pairings = await client.post(
        f"{base}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True}, headers=ah,
    )
    assert pairings.status_code == 201
    match = next(
        m for m in pairings.json() if not m["is_bye"] and m["swiss_round"] == 3
    )
    return base, match, await _login(client, match["player1_username"])


class TestReportReturnedPhotoEnforcement:
    async def test_report_round3_without_returned_photo(self, client: AsyncClient):
        base, match, ph = await _reach_swiss_round_3(client)
        resp = await client.post(
            f"{base}/matches/{match['id']}/report",
            json={"player1_wins": 2, "player2_wins": 0},
            headers=ph,
        )
        assert resp.status_code == 400
        assert resp.json()["detail"] == (
            "Bitte lade zuerst dein RETURNED Foto hoch bevor du das Ergebnis meldest."
        )

    async def test_report_round3_with_two_returned_photos(
        self, client: AsyncClient, tmp_path
    ):
        base, match, ph = await _reach_swiss_round_3(client)
        for _ in range(2):
            up = await client.post(
                f"{base}/photos/RETURNED",
                files={"file": ("returned.jpg", _jpeg(), "image/jpeg")},
                headers=ph,
            )
            assert up.status_code == 201
        assert len(list(tmp_path.iterdir())) == 2

        resp = await client.post(
            f"{base}/matches/{match['id']}/report",
            json={"player1_wins": 2, "player2_wins": 0},
            headers=ph,
        )
        assert resp.status_code == 200


REAL_UPLOAD_DIR = os.path.abspath(Settings.model_fields["upload_dir"].default)


async def test_suite_never_writes_to_real_upload_dir(client: AsyncClient, tmp_path):
    real_before = set(os.listdir(REAL_UPLOAD_DIR)) if os.path.isdir(REAL_UPLOAD_DIR) else set()
    assert os.path.abspath(settings.upload_dir) != REAL_UPLOAD_DIR
    assert os.path.abspath(settings.upload_dir) == os.path.abspath(tmp_path)

    ah, tid, _ = await _setup_draft(client)
    r = await client.post(
        f"/test/tournaments/{tid}/simulate-photos",
        json={"incomplete": False}, headers=ah,
    )
    assert r.status_code == 200

    written = os.listdir(tmp_path)
    assert written
    real_after = set(os.listdir(REAL_UPLOAD_DIR)) if os.path.isdir(REAL_UPLOAD_DIR) else set()
    assert real_after == real_before
