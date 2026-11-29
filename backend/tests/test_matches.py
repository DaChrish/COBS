import pytest
from httpx import AsyncClient

from tests.conftest import NAMES, PW

pytestmark = pytest.mark.asyncio


async def _full_setup(client: AsyncClient, num_players: int = 8):
    """Create tournament with players and generate a draft."""
    admin = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    at = admin.json()["access_token"]
    ah = {"Authorization": f"Bearer {at}"}

    c1 = await client.post("/cubes", json={"name": "C1"}, headers=ah)
    c2 = await client.post("/cubes", json={"name": "C2"}, headers=ah)

    t = await client.post(
        "/tournaments",
        json={"name": "MatchTest", "cube_ids": [c1.json()["id"], c2.json()["id"]]},
        headers=ah,
    )
    tid = t.json()["id"]
    code = t.json()["join_code"]

    await client.patch(f"/tournaments/{tid}", json={"status": "VOTING"}, headers=ah)

    player_tokens = []
    for i in range(num_players):
        j = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": f"p{i}", "password": PW, **NAMES},
        )
        player_tokens.append(j.json()["access_token"])

    # Create draft
    draft_resp = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    draft_id = draft_resp.json()["id"]

    # Get pod id for per-pod pairings
    drafts_resp = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
    pod_id = drafts_resp.json()[0]["pods"][0]["id"]

    return tid, draft_id, ah, player_tokens, pod_id


async def test_generate_pairings(client: AsyncClient):
    tid, did, ah, _, pod_id = await _full_setup(client, 8)

    resp = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True}, headers=ah,
    )
    assert resp.status_code == 201
    matches = resp.json()
    assert len(matches) >= 4  # 4 matches for 8 players


async def test_list_matches(client: AsyncClient):
    tid, did, ah, _, pod_id = await _full_setup(client, 8)
    await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True}, headers=ah,
    )

    resp = await client.get(f"/tournaments/{tid}/drafts/{did}/matches")
    assert resp.status_code == 200
    assert len(resp.json()) >= 4


async def test_report_match(client: AsyncClient):
    tid, did, ah, pts, pod_id = await _full_setup(client, 4)
    pairings = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True}, headers=ah,
    )
    matches = [m for m in pairings.json() if not m["is_bye"]]
    if not matches:
        return  # skip if all byes (unlikely with 4 players)

    match = matches[0]
    mid = match["id"]

    # Try each player token until one succeeds (player in this match)
    resp = None
    for pt in pts:
        resp = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{mid}/report",
            json={"player1_wins": 2, "player2_wins": 1},
            headers={"Authorization": f"Bearer {pt}"},
        )
        if resp.status_code == 200:
            break

    assert resp.status_code == 200


async def test_max_3_swiss_rounds(client: AsyncClient):
    tid, did, ah, _, pod_id = await _full_setup(client, 4)

    # Generate 3 rounds of pairings
    for _ in range(3):
        resp = await client.post(
            f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
            json={"skip_photo_check": True}, headers=ah,
        )
        assert resp.status_code == 201

        # Auto-resolve all matches for this round
        matches_resp = await client.get(f"/tournaments/{tid}/drafts/{did}/matches")
        for m in matches_resp.json():
            if not m["reported"]:
                await client.post(
                    f"/tournaments/{tid}/drafts/{did}/matches/{m['id']}/resolve",
                    json={"player1_wins": 2, "player2_wins": 0},
                    headers=ah,
                )

    # 4th round should fail
    resp = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True}, headers=ah,
    )
    assert resp.status_code == 400


def _collect_broadcasts(monkeypatch) -> list[tuple[str, str, dict | None]]:
    """Replace the live-event broadcast used by the match routes with a collector."""
    from cobs.routes import matches as matches_routes

    events: list[tuple[str, str, dict | None]] = []

    async def fake_broadcast(tournament_id: str, event: str, data: dict | None = None):
        events.append((tournament_id, event, data))

    monkeypatch.setattr(matches_routes.manager, "broadcast", fake_broadcast)
    return events


async def _first_real_match(client: AsyncClient, tid, did, ah, pod_id):
    pairings = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True}, headers=ah,
    )
    assert pairings.status_code == 201
    return [m for m in pairings.json() if not m["is_bye"]][0]


def _token_for(username: str, pts: list[str]) -> dict:
    return {"Authorization": f"Bearer {pts[int(username.removeprefix('p'))]}"}


async def test_report_broadcasts_match_reported_with_draft_id(client: AsyncClient, monkeypatch):
    tid, did, ah, pts, pod_id = await _full_setup(client, 4)
    match = await _first_real_match(client, tid, did, ah, pod_id)
    mid = match["id"]
    events = _collect_broadcasts(monkeypatch)

    # First player reports: match not final yet, event is still sent
    resp = await client.post(
        f"/tournaments/{tid}/drafts/{did}/matches/{mid}/report",
        json={"player1_wins": 2, "player2_wins": 1},
        headers=_token_for(match["player1_username"], pts),
    )
    assert resp.status_code == 200
    assert resp.json()["reported"] is False
    assert events == [(tid, "match_reported", {"match_id": mid, "draft_id": did})]

    # Second player confirms: match final, exactly one more event
    events.clear()
    resp = await client.post(
        f"/tournaments/{tid}/drafts/{did}/matches/{mid}/report",
        json={"player1_wins": 2, "player2_wins": 1},
        headers=_token_for(match["player2_username"], pts),
    )
    assert resp.status_code == 200
    assert resp.json()["reported"] is True
    assert events == [(tid, "match_reported", {"match_id": mid, "draft_id": did})]


async def test_resolve_broadcasts_match_reported_with_draft_id(client: AsyncClient, monkeypatch):
    tid, did, ah, _, pod_id = await _full_setup(client, 4)
    match = await _first_real_match(client, tid, did, ah, pod_id)
    mid = match["id"]
    events = _collect_broadcasts(monkeypatch)

    resp = await client.post(
        f"/tournaments/{tid}/drafts/{did}/matches/{mid}/resolve",
        json={"player1_wins": 2, "player2_wins": 0},
        headers=ah,
    )
    assert resp.status_code == 200
    assert events == [(tid, "match_reported", {"match_id": mid, "draft_id": did})]


async def test_rejected_resolve_broadcasts_nothing(client: AsyncClient, monkeypatch):
    tid, did, ah, _, pod_id = await _full_setup(client, 4)
    match = await _first_real_match(client, tid, did, ah, pod_id)

    # Finish round 1 and start round 2, so round-1 matches are no longer editable
    matches_resp = await client.get(f"/tournaments/{tid}/drafts/{did}/matches")
    for m in matches_resp.json():
        if not m["reported"]:
            r = await client.post(
                f"/tournaments/{tid}/drafts/{did}/matches/{m['id']}/resolve",
                json={"player1_wins": 2, "player2_wins": 0},
                headers=ah,
            )
            assert r.status_code == 200
    r2 = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True}, headers=ah,
    )
    assert r2.status_code == 201

    events = _collect_broadcasts(monkeypatch)
    resp = await client.post(
        f"/tournaments/{tid}/drafts/{did}/matches/{match['id']}/resolve",
        json={"player1_wins": 0, "player2_wins": 2},
        headers=ah,
    )
    assert resp.status_code == 400
    assert events == []


async def _other_tournament(client: AsyncClient, ah: dict) -> tuple[str, str]:
    """A second tournament with its own draft, created by the same admin."""
    c = await client.post("/cubes", json={"name": "Other"}, headers=ah)
    t = await client.post(
        "/tournaments",
        json={"name": "Other", "cube_ids": [c.json()["id"]]},
        headers=ah,
    )
    tid = t.json()["id"]
    code = t.json()["join_code"]
    await client.patch(f"/tournaments/{tid}", json={"status": "VOTING"}, headers=ah)
    for i in range(4):
        j = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": f"other{i}", "password": PW, **NAMES},
        )
        assert j.status_code in (200, 201), j.text
    d = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    assert d.status_code == 201, d.text
    return tid, d.json()["id"]


async def _match_state(client: AsyncClient, tid: str, did: str, mid: str) -> dict:
    r = await client.get(f"/tournaments/{tid}/drafts/{did}/matches")
    return next(m for m in r.json() if m["id"] == mid)


@pytest.mark.parametrize("force", [False, True])
async def test_resolve_match_of_other_tournament_is_404(client: AsyncClient, force):
    tid_b, did_b, ah, _, pod_id = await _full_setup(client, 4)
    match = await _first_real_match(client, tid_b, did_b, ah, pod_id)
    tid_a, did_a = await _other_tournament(client, ah)
    before = await _match_state(client, tid_b, did_b, match["id"])

    resp = await client.post(
        f"/tournaments/{tid_a}/drafts/{did_a}/matches/{match['id']}/resolve",
        json={"player1_wins": 2, "player2_wins": 0, "force": force},
        headers=ah,
    )
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Match not found"
    assert await _match_state(client, tid_b, did_b, match["id"]) == before


async def test_resolve_match_under_wrong_draft_of_same_tournament_url_is_404(client: AsyncClient):
    tid_b, did_b, ah, _, pod_id = await _full_setup(client, 4)
    match = await _first_real_match(client, tid_b, did_b, ah, pod_id)
    _, did_a = await _other_tournament(client, ah)

    resp = await client.post(
        f"/tournaments/{tid_b}/drafts/{did_a}/matches/{match['id']}/resolve",
        json={"player1_wins": 2, "player2_wins": 0, "force": True},
        headers=ah,
    )
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Match not found"


async def test_report_match_of_other_tournament_is_404(client: AsyncClient):
    tid_b, did_b, ah, pts, pod_id = await _full_setup(client, 4)
    match = await _first_real_match(client, tid_b, did_b, ah, pod_id)
    tid_a, did_a = await _other_tournament(client, ah)
    before = await _match_state(client, tid_b, did_b, match["id"])

    resp = await client.post(
        f"/tournaments/{tid_a}/drafts/{did_a}/matches/{match['id']}/report",
        json={"player1_wins": 2, "player2_wins": 1},
        headers=_token_for(match["player1_username"], pts),
    )
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Match not found"
    assert await _match_state(client, tid_b, did_b, match["id"]) == before
