from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient

from cobs.logic.ws_manager import manager
from cobs.routes import timer as timer_routes
from tests.conftest import NAMES, PW

pytestmark = pytest.mark.asyncio


async def _setup_pod(client: AsyncClient):
    """Create tournament with draft, return admin headers + pod_id."""
    admin = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    ah = {"Authorization": f"Bearer {admin.json()['access_token']}"}

    cube = await client.post("/cubes", json={"name": "TimerCube"}, headers=ah)

    t = await client.post(
        "/tournaments",
        json={"name": "TimerTest", "cube_ids": [cube.json()["id"]]},
        headers=ah,
    )
    tid = t.json()["id"]
    code = t.json()["join_code"]

    await client.patch(f"/tournaments/{tid}", json={"status": "VOTING"}, headers=ah)

    for i in range(4):
        await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": f"timerp{i}", "password": PW, **NAMES},
        )

    draft = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    pod_id = draft.json()["pods"][0]["id"]

    return tid, pod_id, ah


async def test_set_timer(client: AsyncClient):
    tid, pod_id, ah = await _setup_pod(client)

    resp = await client.post(
        f"/tournaments/{tid}/pods/{pod_id}/timer",
        json={"minutes": 45},
        headers=ah,
    )
    assert resp.status_code == 200
    assert resp.json()["timer_ends_at"] is not None


async def test_clear_timer(client: AsyncClient):
    tid, pod_id, ah = await _setup_pod(client)

    # Set then clear
    await client.post(
        f"/tournaments/{tid}/pods/{pod_id}/timer",
        json={"minutes": 45},
        headers=ah,
    )
    resp = await client.post(
        f"/tournaments/{tid}/pods/{pod_id}/timer",
        json={"minutes": None},
        headers=ah,
    )
    assert resp.status_code == 200
    assert resp.json()["timer_ends_at"] is None


# --- Pause, resume, adjust ---

T = datetime(2026, 11, 28, 18, 0, 0, tzinfo=timezone.utc)


class _Clock:
    """Fixes cobs.routes.timer._now() to a settable point in time."""

    def __init__(self, monkeypatch):
        self.now = T
        monkeypatch.setattr(timer_routes, "_now", lambda: self.now)


def _url(tid: str, pod_id: str, action: str = "") -> str:
    base = f"/tournaments/{tid}/pods/{pod_id}/timer"
    return f"{base}/{action}" if action else base


async def _pod_of(client: AsyncClient, tid: str, pod_id: str) -> dict:
    drafts = (await client.get(f"/tournaments/{tid}/drafts")).json()
    return next(p for d in drafts for p in d["pods"] if p["id"] == pod_id)


async def test_pause_stores_remaining_seconds(client: AsyncClient, monkeypatch):
    tid, pod_id, ah = await _setup_pod(client)
    clock = _Clock(monkeypatch)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)

    clock.now = T + timedelta(minutes=10, seconds=30)
    r = await client.post(_url(tid, pod_id, "pause"), headers=ah)
    assert r.status_code == 200, r.text
    assert r.json()["timer_paused_remaining"] == 34 * 60 + 30
    assert r.json()["timer_ends_at"] is None
    pod = await _pod_of(client, tid, pod_id)
    assert (pod["timer_ends_at"], pod["timer_paused_remaining"]) == (None, 34 * 60 + 30)


async def test_resume_continues_from_remaining(client: AsyncClient, monkeypatch):
    tid, pod_id, ah = await _setup_pod(client)
    clock = _Clock(monkeypatch)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)
    clock.now = T + timedelta(minutes=10, seconds=30)
    await client.post(_url(tid, pod_id, "pause"), headers=ah)

    clock.now = T + timedelta(minutes=20)
    r = await client.post(_url(tid, pod_id, "resume"), headers=ah)
    assert r.status_code == 200, r.text
    assert r.json()["timer_ends_at"] == (
        T + timedelta(minutes=20, seconds=34 * 60 + 30)
    ).isoformat()
    assert r.json()["timer_paused_remaining"] is None


async def test_pause_after_expiry_is_negative(client: AsyncClient, monkeypatch):
    tid, pod_id, ah = await _setup_pod(client)
    clock = _Clock(monkeypatch)
    await client.post(_url(tid, pod_id), json={"minutes": 1}, headers=ah)

    clock.now = T + timedelta(minutes=3)
    r = await client.post(_url(tid, pod_id, "pause"), headers=ah)
    assert r.status_code == 200, r.text
    assert r.json()["timer_paused_remaining"] == -120

    clock.now = T + timedelta(minutes=5)
    r2 = await client.post(_url(tid, pod_id, "resume"), headers=ah)
    assert r2.status_code == 200, r2.text
    assert r2.json()["timer_ends_at"] == (T + timedelta(minutes=3)).isoformat()


@pytest.mark.parametrize("delta,expected", [(-5, 40), (-1, 44), (1, 46), (5, 50)])
async def test_adjust_running(client: AsyncClient, monkeypatch, delta, expected):
    tid, pod_id, ah = await _setup_pod(client)
    clock = _Clock(monkeypatch)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)

    clock.now = T + timedelta(minutes=7)
    r = await client.post(_url(tid, pod_id, "adjust"), json={"minutes": delta}, headers=ah)
    assert r.status_code == 200, r.text
    assert r.json()["timer_ends_at"] == (T + timedelta(minutes=expected)).isoformat()
    assert r.json()["timer_paused_remaining"] is None


async def test_adjust_paused_changes_remaining(client: AsyncClient, monkeypatch):
    tid, pod_id, ah = await _setup_pod(client)
    clock = _Clock(monkeypatch)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)
    clock.now = T + timedelta(minutes=15)
    await client.post(_url(tid, pod_id, "pause"), headers=ah)

    r = await client.post(_url(tid, pod_id, "adjust"), json={"minutes": -1}, headers=ah)
    assert r.status_code == 200, r.text
    assert r.json()["timer_paused_remaining"] == 1740
    assert r.json()["timer_ends_at"] is None


async def test_adjust_into_negative_allowed(client: AsyncClient, monkeypatch):
    tid, pod_id, ah = await _setup_pod(client)
    _Clock(monkeypatch)
    await client.post(_url(tid, pod_id), json={"minutes": 2}, headers=ah)

    r = await client.post(_url(tid, pod_id, "adjust"), json={"minutes": -5}, headers=ah)
    assert r.status_code == 200, r.text
    assert r.json()["timer_ends_at"] == (T - timedelta(minutes=3)).isoformat()


@pytest.mark.parametrize("minutes", [0, 61, -61])
async def test_adjust_rejects(client: AsyncClient, minutes):
    tid, pod_id, ah = await _setup_pod(client)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)
    r = await client.post(_url(tid, pod_id, "adjust"), json={"minutes": minutes}, headers=ah)
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], str)


async def test_adjust_without_timer(client: AsyncClient):
    tid, pod_id, ah = await _setup_pod(client)
    r = await client.post(_url(tid, pod_id, "adjust"), json={"minutes": 5}, headers=ah)
    assert r.status_code == 400
    assert r.json() == {"detail": "Kein Timer gesetzt"}


async def test_pause_without_timer(client: AsyncClient):
    tid, pod_id, ah = await _setup_pod(client)
    r = await client.post(_url(tid, pod_id, "pause"), headers=ah)
    assert r.status_code == 400
    assert r.json() == {"detail": "Kein Timer gesetzt"}


async def test_pause_twice(client: AsyncClient):
    tid, pod_id, ah = await _setup_pod(client)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)
    await client.post(_url(tid, pod_id, "pause"), headers=ah)
    r = await client.post(_url(tid, pod_id, "pause"), headers=ah)
    assert r.status_code == 400
    assert r.json() == {"detail": "Timer ist schon pausiert"}


async def test_resume_running(client: AsyncClient):
    tid, pod_id, ah = await _setup_pod(client)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)
    r = await client.post(_url(tid, pod_id, "resume"), headers=ah)
    assert r.status_code == 400
    assert r.json() == {"detail": "Timer ist nicht pausiert"}


async def test_resume_without_timer(client: AsyncClient):
    tid, pod_id, ah = await _setup_pod(client)
    r = await client.post(_url(tid, pod_id, "resume"), headers=ah)
    assert r.status_code == 400
    assert r.json() == {"detail": "Timer ist nicht pausiert"}


async def test_set_timer_clears_pause(client: AsyncClient, monkeypatch):
    tid, pod_id, ah = await _setup_pod(client)
    _Clock(monkeypatch)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)
    await client.post(_url(tid, pod_id, "pause"), headers=ah)

    r = await client.post(_url(tid, pod_id), json={"minutes": 10}, headers=ah)
    assert r.status_code == 200
    assert r.json() == {
        "pod_id": pod_id,
        "timer_ends_at": (T + timedelta(minutes=10)).isoformat(),
        "timer_paused_remaining": None,
    }
    pod = await _pod_of(client, tid, pod_id)
    assert pod["timer_paused_remaining"] is None


@pytest.mark.parametrize("per_pod", [True, False])
async def test_pairings_clear_pause(client: AsyncClient, per_pod):
    tid, pod_id, ah = await _setup_pod(client)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)
    await client.post(_url(tid, pod_id, "pause"), headers=ah)
    drafts = (await client.get(f"/tournaments/{tid}/drafts")).json()
    did = drafts[0]["id"]

    path = f"/pods/{pod_id}/pairings" if per_pod else "/pairings"
    r = await client.post(
        f"/tournaments/{tid}/drafts/{did}{path}",
        json={"skip_photo_check": True},
        headers=ah,
    )
    assert r.status_code == 201, r.text
    pod = await _pod_of(client, tid, pod_id)
    assert (pod["timer_ends_at"], pod["timer_paused_remaining"]) == (None, None)


async def test_reset_round_clears_pause(client: AsyncClient):
    tid, pod_id, ah = await _setup_pod(client)
    did = (await client.get(f"/tournaments/{tid}/drafts")).json()[0]["id"]
    r = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True},
        headers=ah,
    )
    assert r.status_code == 201, r.text
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)
    await client.post(_url(tid, pod_id, "pause"), headers=ah)

    r = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/reset-round",
        json={"force": False},
        headers=ah,
    )
    assert r.status_code == 200, r.text
    pod = next(
        p
        for p in (await client.get(f"/tournaments/{tid}/drafts")).json()[0]["pods"]
        if p["id"] == pod_id
    )
    assert (pod["timer_ends_at"], pod["timer_paused_remaining"]) == (None, None)


async def test_timer_of_other_tournament_is_404(client: AsyncClient):
    tid, pod_id, ah = await _setup_pod(client)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)
    before = await _pod_of(client, tid, pod_id)

    cube = await client.post("/cubes", json={"name": "OtherCube"}, headers=ah)
    other = await client.post(
        "/tournaments",
        json={"name": "Other", "cube_ids": [cube.json()["id"]]},
        headers=ah,
    )
    other_tid = other.json()["id"]

    for action, body in [
        ("", {"minutes": 10}),
        ("pause", None),
        ("resume", None),
        ("adjust", {"minutes": 5}),
    ]:
        r = await client.post(_url(other_tid, pod_id, action), json=body, headers=ah)
        assert r.status_code == 404, (action, r.text)
        assert r.json() == {"detail": "Pod not found"}

    assert await _pod_of(client, tid, pod_id) == before


async def test_timer_update_event_carries_pause(client: AsyncClient, monkeypatch):
    tid, pod_id, ah = await _setup_pod(client)
    _Clock(monkeypatch)
    await client.post(_url(tid, pod_id), json={"minutes": 45}, headers=ah)

    events: list[tuple[str, str, dict | None]] = []

    async def fake_broadcast(tournament_id: str, event: str, data: dict | None = None):
        events.append((tournament_id, event, data))

    monkeypatch.setattr(manager, "broadcast", fake_broadcast)
    r = await client.post(_url(tid, pod_id, "pause"), headers=ah)
    assert r.status_code == 200, r.text
    assert events == [
        (
            tid,
            "timer_update",
            {"pod_id": pod_id, "timer_ends_at": None, "timer_paused_remaining": 2700},
        )
    ]
