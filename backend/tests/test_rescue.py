import uuid

from httpx import AsyncClient

from cobs.logic.points import count_reported
from cobs.models.match import Match
from tests.conftest import PW


async def _setup(
    client: AsyncClient, num_players: int = 16, num_cubes: int = 3
) -> tuple[str, str, dict, list[dict]]:
    """Test tournament with one draft. Returns (tid, did, admin headers, pods by pod_number)."""
    admin = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    ah = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    t = await client.post(
        "/test/tournament",
        json={"num_players": num_players, "num_cubes": num_cubes, "seed": 7},
        headers=ah,
    )
    assert t.status_code == 201
    tid = t.json()["tournament_id"]
    draft = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    assert draft.status_code == 201
    did = draft.json()["id"]
    pods = sorted(draft.json()["pods"], key=lambda p: p["pod_number"])
    return tid, did, ah, pods


async def _pair(client: AsyncClient, tid: str, did: str, ah: dict, pod_id: str) -> list[dict]:
    r = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True},
        headers=ah,
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _simulate(client: AsyncClient, tid: str, ah: dict) -> None:
    r = await client.post(
        f"/test/tournaments/{tid}/simulate-results",
        json={"with_conflicts": False},
        headers=ah,
    )
    assert r.status_code == 200, r.text


async def _players(client: AsyncClient, tid: str, ah: dict) -> dict[str, dict]:
    r = await client.get(f"/tournaments/{tid}", headers=ah)
    assert r.status_code == 200
    return {p["id"]: p for p in r.json()["players"]}


async def _standings(client: AsyncClient, tid: str) -> dict[str, int]:
    r = await client.get(f"/tournaments/{tid}/standings")
    assert r.status_code == 200
    return {e["player_id"]: e["match_points"] for e in r.json()}


def _collect_broadcasts(monkeypatch) -> list[tuple[str, str, dict | None]]:
    """Replace the live-event broadcast with a collector."""
    from cobs.logic.ws_manager import manager

    events: list[tuple[str, str, dict | None]] = []

    async def fake_broadcast(tournament_id: str, event: str, data: dict | None = None):
        events.append((tournament_id, event, data))

    monkeypatch.setattr(manager, "broadcast", fake_broadcast)
    return events


async def _matches(client: AsyncClient, tid: str, did: str) -> list[dict]:
    r = await client.get(f"/tournaments/{tid}/drafts/{did}/matches")
    assert r.status_code == 200
    return r.json()


class TestLockedResultCorrection:
    async def test_locked_result_without_force_still_rejected(self, client):
        tid, did, ah, pods = await _setup(client)
        pod_id = pods[0]["id"]
        round1 = await _pair(client, tid, did, ah, pod_id)
        m1 = next(m for m in round1 if not m["is_bye"])["id"]
        await _simulate(client, tid, ah)
        await _pair(client, tid, did, ah, pod_id)

        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{m1}/resolve",
            json={"player1_wins": 0, "player2_wins": 2},
            headers=ah,
        )
        assert r.status_code == 400
        assert r.json()["detail"] == "Match can no longer be edited — next round or draft already started"

    async def test_locked_result_with_force_is_corrected(self, client):
        tid, did, ah, pods = await _setup(client)
        assert pods[0]["pod_size"] % 2 == 0  # no bye blurs the expected points
        pod_id = pods[0]["id"]
        round1 = await _pair(client, tid, did, ah, pod_id)
        match = next(m for m in round1 if not m["is_bye"])
        m1, p1, p2 = match["id"], match["player1_id"], match["player2_id"]
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{m1}/resolve",
            json={"player1_wins": 2, "player2_wins": 0},
            headers=ah,
        )
        assert r.status_code == 200
        await _simulate(client, tid, ah)
        await _pair(client, tid, did, ah, pod_id)

        ids_round2_before = sorted(
            m["id"] for m in await _matches(client, tid, did) if m["swiss_round"] == 2
        )
        players = await _players(client, tid, ah)
        assert (players[p1]["match_points"], players[p2]["match_points"]) == (3, 0)

        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{m1}/resolve",
            json={"player1_wins": 0, "player2_wins": 2, "force": True},
            headers=ah,
        )
        assert r.status_code == 200
        assert (r.json()["player1_wins"], r.json()["player2_wins"]) == (0, 2)

        players = await _players(client, tid, ah)
        assert (players[p1]["match_points"], players[p2]["match_points"]) == (0, 3)
        assert (players[p1]["game_wins"], players[p1]["game_losses"]) == (0, 2)
        standings = await _standings(client, tid)
        assert (standings[p1], standings[p2]) == (0, 3)

        # Later pairings stay: round 2 keeps the very same matches
        ids_round2_after = sorted(
            m["id"] for m in await _matches(client, tid, did) if m["swiss_round"] == 2
        )
        assert ids_round2_after == ids_round2_before

    async def test_force_correction_in_previous_draft(self, client):
        tid, did, ah, pods = await _setup(client)
        for _ in range(3):
            for pod in pods:
                await _pair(client, tid, did, ah, pod["id"])
            await _simulate(client, tid, ah)
        draft2 = await client.post(
            f"/tournaments/{tid}/drafts", json={"skip_photo_check": True}, headers=ah
        )
        assert draft2.status_code == 201, draft2.text

        match = next(
            m for m in await _matches(client, tid, did)
            if not m["is_bye"] and m["player1_wins"] != m["player2_wins"]
        )
        assert match["editable"] is False
        before = (await _players(client, tid, ah))[match["player1_id"]]["match_points"]
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{match['id']}/resolve",
            json={
                "player1_wins": match["player2_wins"],
                "player2_wins": match["player1_wins"],
                "force": True,
            },
            headers=ah,
        )
        assert r.status_code == 200
        players = await _players(client, tid, ah)
        assert players[match["player1_id"]]["match_points"] != before
        assert (await _standings(client, tid)) == {
            pid: players[pid]["match_points"] for pid in players
        }

    async def test_bye_cannot_be_resolved(self, client):
        tid, did, ah, pods = await _setup(client, num_players=5)
        assert len(pods) == 1
        round1 = await _pair(client, tid, did, ah, pods[0]["id"])
        bye_id = next(m for m in round1 if m["is_bye"])["id"]

        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{bye_id}/resolve",
            json={"player1_wins": 0, "player2_wins": 0, "force": True},
            headers=ah,
        )
        assert r.status_code == 400
        assert r.json()["detail"] == "Ein Bye hat kein Ergebnis"

    def test_count_reported_counts_partial_reports_and_skips_byes(self):
        def match(**kwargs) -> Match:
            fields = dict(
                pod_id=uuid.uuid4(),
                swiss_round=1,
                player1_id=uuid.uuid4(),
                player2_id=uuid.uuid4(),
                is_bye=False,
                reported=False,
                p1_reported_p1_wins=None,
                p1_reported_p2_wins=None,
                p2_reported_p1_wins=None,
                p2_reported_p2_wins=None,
            )
            fields.update(kwargs)
            return Match(**fields)

        reported = match(reported=True, player1_wins=2, player2_wins=1)
        partial = match(p1_reported_p1_wins=2)
        open_ = match()
        bye = match(is_bye=True, reported=True, player2_id=None, player1_wins=2)
        assert count_reported([reported, partial, open_, bye]) == 2
