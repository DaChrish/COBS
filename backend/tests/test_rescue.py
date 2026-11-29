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
        assert ids_round2_before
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


async def _reset_round(
    client: AsyncClient, tid: str, did: str, ah: dict, pod_id: str, force: bool
):
    return await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/reset-round",
        json={"force": force},
        headers=ah,
    )


async def _pod_matches(client: AsyncClient, tid: str, did: str, pod_id: str) -> list[dict]:
    return [m for m in await _matches(client, tid, did) if m["pod_id"] == pod_id]


class TestResetRound:
    async def test_reset_unreported_round_deletes_it(self, client):
        tid, did, ah, pods = await _setup(client)
        pod1 = pods[0]["id"]
        assert pods[0]["pod_size"] == 8
        await _pair(client, tid, did, ah, pod1)

        r = await _reset_round(client, tid, did, ah, pod1, force=False)
        assert r.status_code == 200
        assert r.json() == {"pod_id": pod1, "swiss_round": 1, "deleted_matches": 4}
        assert await _pod_matches(client, tid, did, pod1) == []

    async def test_reported_round_needs_force(self, client):
        tid, did, ah, pods = await _setup(client)
        pod1 = pods[0]["id"]
        await _pair(client, tid, did, ah, pod1)
        await _simulate(client, tid, ah)

        r = await _reset_round(client, tid, did, ah, pod1, force=False)
        assert r.status_code == 409
        assert r.json()["detail"] == (
            "Runde 1 hat schon 4 gemeldete Ergebnisse. Zurücksetzen bitte bestätigen."
        )
        assert len(await _pod_matches(client, tid, did, pod1)) == 4

    async def test_forced_reset_restores_points(self, client):
        tid, did, ah, pods = await _setup(client)
        pod1 = pods[0]["id"]
        await _pair(client, tid, did, ah, pod1)
        await _simulate(client, tid, ah)
        points_after_round1 = {
            pid: p["match_points"] for pid, p in (await _players(client, tid, ah)).items()
        }
        await _pair(client, tid, did, ah, pod1)
        await _simulate(client, tid, ah)
        assert {
            pid: p["match_points"] for pid, p in (await _players(client, tid, ah)).items()
        } != points_after_round1

        r = await _reset_round(client, tid, did, ah, pod1, force=True)
        assert r.status_code == 200
        assert r.json()["swiss_round"] == 2
        assert r.json()["deleted_matches"] == 4
        assert {
            pid: p["match_points"] for pid, p in (await _players(client, tid, ah)).items()
        } == points_after_round1
        assert await _standings(client, tid) == points_after_round1
        assert {m["swiss_round"] for m in await _pod_matches(client, tid, did, pod1)} == {1}

        # Pairing the round again works
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/pods/{pod1}/pairings",
            json={"skip_photo_check": True},
            headers=ah,
        )
        assert r.status_code == 201

    async def test_reset_removes_bye_points(self, client):
        tid, did, ah, pods = await _setup(client, num_players=5)
        assert len(pods) == 1
        pod1 = pods[0]["id"]
        round1 = await _pair(client, tid, did, ah, pod1)
        bye_player = next(m for m in round1 if m["is_bye"])["player1_id"]
        players = await _players(client, tid, ah)
        assert (players[bye_player]["match_points"], players[bye_player]["game_wins"]) == (3, 2)

        r = await _reset_round(client, tid, did, ah, pod1, force=False)
        assert r.status_code == 200
        assert r.json()["deleted_matches"] == 3
        players = await _players(client, tid, ah)
        assert players[bye_player]["match_points"] == 0
        assert players[bye_player]["game_wins"] == 0
        assert (await _standings(client, tid))[bye_player] == 0

    async def test_other_pod_untouched(self, client):
        tid, did, ah, pods = await _setup(client)
        pod1, pod2 = pods[0]["id"], pods[1]["id"]
        await _pair(client, tid, did, ah, pod1)
        await _pair(client, tid, did, ah, pod2)
        pod2_before = await _pod_matches(client, tid, did, pod2)
        assert len(pod2_before) == 4

        r = await _reset_round(client, tid, did, ah, pod1, force=False)
        assert r.status_code == 200
        assert await _pod_matches(client, tid, did, pod2) == pod2_before

    async def test_reset_clears_pod_timer(self, client):
        tid, did, ah, pods = await _setup(client)
        pod1 = pods[0]["id"]
        await _pair(client, tid, did, ah, pod1)
        r = await client.post(
            f"/tournaments/{tid}/pods/{pod1}/timer", json={"minutes": 30}, headers=ah
        )
        assert r.json()["timer_ends_at"] is not None

        r = await _reset_round(client, tid, did, ah, pod1, force=False)
        assert r.status_code == 200
        draft = await client.get(f"/tournaments/{tid}/drafts/{did}", headers=ah)
        pod = next(p for p in draft.json()["pods"] if p["id"] == pod1)
        assert pod["timer_ends_at"] is None

    async def test_later_draft_blocks(self, client):
        tid, did, ah, pods = await _setup(client)
        for _ in range(3):
            for pod in pods:
                await _pair(client, tid, did, ah, pod["id"])
            await _simulate(client, tid, ah)
        draft2 = await client.post(
            f"/tournaments/{tid}/drafts", json={"skip_photo_check": True}, headers=ah
        )
        assert draft2.status_code == 201, draft2.text

        r = await _reset_round(client, tid, did, ah, pods[0]["id"], force=True)
        assert r.status_code == 409
        assert r.json()["detail"] == "Es gibt schon einen späteren Draft"
        assert len(await _pod_matches(client, tid, did, pods[0]["id"])) == 12

    async def test_pod_without_matches(self, client):
        tid, did, ah, pods = await _setup(client)
        r = await _reset_round(client, tid, did, ah, pods[0]["id"], force=False)
        assert r.status_code == 400
        assert r.json()["detail"] == "Pod hat noch keine Runde"

    async def test_finished_tournament_blocks(self, client):
        tid, did, ah, pods = await _setup(client)
        pod1 = pods[0]["id"]
        await _pair(client, tid, did, ah, pod1)
        r = await client.patch(f"/tournaments/{tid}", json={"status": "FINISHED"}, headers=ah)
        assert r.status_code == 200, r.text

        r = await _reset_round(client, tid, did, ah, pod1, force=True)
        assert r.status_code == 400
        assert r.json()["detail"] == "Turnier ist beendet"
        assert len(await _pod_matches(client, tid, did, pod1)) == 4

    async def test_foreign_tournament_is_404(self, client):
        tid, did, ah, pods = await _setup(client)
        pod1 = pods[0]["id"]
        await _pair(client, tid, did, ah, pod1)
        other = await client.post(
            "/test/tournament",
            json={"num_players": 8, "num_cubes": 1, "seed": 8},
            headers=ah,
        )
        assert other.status_code == 201
        other_tid = other.json()["tournament_id"]

        r = await _reset_round(client, other_tid, did, ah, pod1, force=True)
        assert r.status_code == 404
        assert r.json()["detail"] == "Pod not found"
        assert len(await _pod_matches(client, tid, did, pod1)) == 4

    async def test_pod_of_other_draft_is_404(self, client):
        tid, did, ah, pods = await _setup(client)
        pod1 = pods[0]["id"]
        await _pair(client, tid, did, ah, pod1)

        r = await _reset_round(client, tid, str(uuid.uuid4()), ah, pod1, force=True)
        assert r.status_code == 404
        assert r.json()["detail"] == "Pod not found"
        assert len(await _pod_matches(client, tid, did, pod1)) == 4

    async def test_requires_admin(self, client):
        tid, did, ah, pods = await _setup(client)
        pod1 = pods[0]["id"]
        await _pair(client, tid, did, ah, pod1)
        login = await client.post(
            "/auth/login", json={"username": "Spieler 1", "password": "test"}
        )
        assert login.status_code == 200
        ph = {"Authorization": f"Bearer {login.json()['access_token']}"}

        r = await _reset_round(client, tid, did, ph, pod1, force=True)
        assert r.status_code == 403
        assert len(await _pod_matches(client, tid, did, pod1)) == 4

    async def test_broadcasts_round_reset(self, client, monkeypatch):
        tid, did, ah, pods = await _setup(client)
        pod1 = pods[0]["id"]
        await _pair(client, tid, did, ah, pod1)
        events = _collect_broadcasts(monkeypatch)

        r = await _reset_round(client, tid, did, ah, pod1, force=False)
        assert r.status_code == 200
        assert ("round_reset", {"draft_id": did, "pod_id": pod1, "swiss_round": 1}) in [
            (e, d) for _, e, d in events
        ]
        assert (tid, "round_reset") in [(t, e) for t, e, _ in events]


async def _reset_draft(client: AsyncClient, tid: str, did: str, ah: dict, force: bool):
    return await client.post(
        f"/tournaments/{tid}/drafts/{did}/reset",
        json={"force": force},
        headers=ah,
    )


async def _drafts(client: AsyncClient, tid: str) -> list[dict]:
    r = await client.get(f"/tournaments/{tid}/drafts")
    assert r.status_code == 200
    return r.json()


async def _tournament_status(client: AsyncClient, tid: str) -> str:
    r = await client.get(f"/tournaments/{tid}")
    assert r.status_code == 200
    return r.json()["status"]


async def _finish_draft_and_start_next(
    client: AsyncClient, tid: str, did: str, ah: dict, pods: list[dict]
) -> str:
    """Play all three swiss rounds of the draft, then create the next one."""
    for _ in range(3):
        for pod in pods:
            await _pair(client, tid, did, ah, pod["id"])
        await _simulate(client, tid, ah)
    draft2 = await client.post(
        f"/tournaments/{tid}/drafts", json={"skip_photo_check": True}, headers=ah
    )
    assert draft2.status_code == 201, draft2.text
    return draft2.json()["id"]


class TestResetDraft:
    async def test_reset_fresh_draft(self, client):
        tid, did, ah, pods = await _setup(client)

        r = await _reset_draft(client, tid, did, ah, force=False)
        assert r.status_code == 200
        assert r.json() == {"draft_id": did, "round_number": 1}
        assert await _drafts(client, tid) == []
        assert await _tournament_status(client, tid) == "VOTING"

    async def test_reset_then_recreate_gets_round_one(self, client):
        tid, did, ah, pods = await _setup(client)
        r = await _reset_draft(client, tid, did, ah, force=False)
        assert r.status_code == 200

        again = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
        assert again.status_code == 201, again.text
        assert again.json()["round_number"] == 1

    async def test_reset_second_draft_reactivates_first(self, client):
        tid, did, ah, pods = await _setup(client)
        for _ in range(3):
            for pod in pods:
                await _pair(client, tid, did, ah, pod["id"])
            await _simulate(client, tid, ah)
        points_after_draft1 = {
            pid: p["match_points"] for pid, p in (await _players(client, tid, ah)).items()
        }
        draft2 = await client.post(
            f"/tournaments/{tid}/drafts", json={"skip_photo_check": True}, headers=ah
        )
        assert draft2.status_code == 201, draft2.text
        did2 = draft2.json()["id"]

        r = await _reset_draft(client, tid, did2, ah, force=False)
        assert r.status_code == 200
        assert r.json() == {"draft_id": did2, "round_number": 2}
        drafts = await _drafts(client, tid)
        assert [(d["round_number"], d["status"]) for d in drafts] == [(1, "ACTIVE")]
        assert await _tournament_status(client, tid) == "DRAFTING"
        assert {
            pid: p["match_points"] for pid, p in (await _players(client, tid, ah)).items()
        } == points_after_draft1

    async def test_forced_reset_of_second_draft_keeps_draft1_points(self, client):
        tid, did, ah, pods = await _setup(client)
        for _ in range(3):
            for pod in pods:
                await _pair(client, tid, did, ah, pod["id"])
            await _simulate(client, tid, ah)
        points_after_draft1 = {
            pid: p["match_points"] for pid, p in (await _players(client, tid, ah)).items()
        }
        draft2 = await client.post(
            f"/tournaments/{tid}/drafts", json={"skip_photo_check": True}, headers=ah
        )
        assert draft2.status_code == 201, draft2.text
        did2 = draft2.json()["id"]
        for pod in draft2.json()["pods"]:
            await _pair(client, tid, did2, ah, pod["id"])
        await _simulate(client, tid, ah)
        assert {
            pid: p["match_points"] for pid, p in (await _players(client, tid, ah)).items()
        } != points_after_draft1

        r = await _reset_draft(client, tid, did2, ah, force=True)
        assert r.status_code == 200
        assert {
            pid: p["match_points"] for pid, p in (await _players(client, tid, ah)).items()
        } == points_after_draft1
        assert await _standings(client, tid) == points_after_draft1
        assert len(await _matches(client, tid, did)) == 24

    async def test_reported_results_need_force(self, client):
        tid, did, ah, pods = await _setup(client)
        assert [p["pod_size"] for p in pods] == [8, 8]
        for pod in pods:
            await _pair(client, tid, did, ah, pod["id"])
        await _simulate(client, tid, ah)

        r = await _reset_draft(client, tid, did, ah, force=False)
        assert r.status_code == 409
        assert r.json()["detail"] == (
            "Draft hat schon 8 gemeldete Ergebnisse. Zurücksetzen bitte bestätigen."
        )
        assert len(await _drafts(client, tid)) == 1
        assert len(await _matches(client, tid, did)) == 8

        r = await _reset_draft(client, tid, did, ah, force=True)
        assert r.status_code == 200
        assert all(p["match_points"] == 0 for p in (await _players(client, tid, ah)).values())
        assert all(p["game_wins"] == 0 for p in (await _players(client, tid, ah)).values())
        assert await _drafts(client, tid) == []

    async def test_draft_with_photos_cannot_be_reset_even_with_force(
        self, client, upload_dir
    ):
        tid, did, ah, pods = await _setup(client)
        r = await client.post(
            f"/test/tournaments/{tid}/simulate-photos",
            json={"incomplete": False},
            headers=ah,
        )
        assert r.status_code == 200, r.text
        files_before = sorted(p.name for p in upload_dir.iterdir())
        assert files_before
        status_before = (
            await client.get(f"/tournaments/{tid}/drafts/{did}/photos/status", headers=ah)
        ).json()

        r = await _reset_draft(client, tid, did, ah, force=False)
        assert r.status_code == 409
        assert r.json()["detail"].endswith(" Fotos und kann nicht zurückgesetzt werden")

        r = await _reset_draft(client, tid, did, ah, force=True)
        assert r.status_code == 409
        detail = r.json()["detail"]
        assert detail.startswith("Draft hat ")
        assert detail.endswith(" Fotos und kann nicht zurückgesetzt werden")
        assert len(await _drafts(client, tid)) == 1
        assert sorted(p.name for p in upload_dir.iterdir()) == files_before
        assert (
            await client.get(f"/tournaments/{tid}/drafts/{did}/photos/status", headers=ah)
        ).json() == status_before

    async def test_only_last_draft(self, client):
        tid, did, ah, pods = await _setup(client)
        await _finish_draft_and_start_next(client, tid, did, ah, pods)

        r = await _reset_draft(client, tid, did, ah, force=True)
        assert r.status_code == 409
        assert r.json()["detail"] == "Nur der letzte Draft kann zurückgesetzt werden"
        assert len(await _drafts(client, tid)) == 2
        assert len(await _matches(client, tid, did)) == 24

    async def test_finished_tournament_blocks(self, client):
        tid, did, ah, pods = await _setup(client)
        r = await client.patch(f"/tournaments/{tid}", json={"status": "FINISHED"}, headers=ah)
        assert r.status_code == 200, r.text

        r = await _reset_draft(client, tid, did, ah, force=True)
        assert r.status_code == 400
        assert r.json()["detail"] == "Turnier ist beendet"
        assert len(await _drafts(client, tid)) == 1

    async def test_foreign_tournament_is_404(self, client):
        tid, did, ah, pods = await _setup(client)
        other = await client.post(
            "/test/tournament",
            json={"num_players": 8, "num_cubes": 1, "seed": 8},
            headers=ah,
        )
        assert other.status_code == 201
        other_tid = other.json()["tournament_id"]

        r = await _reset_draft(client, other_tid, did, ah, force=True)
        assert r.status_code == 404
        assert r.json()["detail"] == "Draft not found"
        assert len(await _drafts(client, tid)) == 1

    async def test_requires_admin(self, client):
        tid, did, ah, pods = await _setup(client)
        login = await client.post(
            "/auth/login", json={"username": "Spieler 1", "password": "test"}
        )
        assert login.status_code == 200
        ph = {"Authorization": f"Bearer {login.json()['access_token']}"}

        r = await _reset_draft(client, tid, did, ph, force=True)
        assert r.status_code == 403
        assert len(await _drafts(client, tid)) == 1

    async def test_broadcasts_draft_reset(self, client, monkeypatch):
        tid, did, ah, pods = await _setup(client)
        events = _collect_broadcasts(monkeypatch)

        r = await _reset_draft(client, tid, did, ah, force=False)
        assert r.status_code == 200
        assert (tid, "draft_reset", {"draft_id": did}) in events

    async def test_first_draft_reset_broadcasts_status_changed(self, client, monkeypatch):
        tid, did, ah, pods = await _setup(client)
        events = _collect_broadcasts(monkeypatch)

        r = await _reset_draft(client, tid, did, ah, force=False)
        assert r.status_code == 200
        assert (tid, "status_changed", {"status": "VOTING"}) in events

    async def test_second_draft_reset_keeps_status_silent(self, client, monkeypatch):
        tid, did, ah, pods = await _setup(client)
        did2 = await _finish_draft_and_start_next(client, tid, did, ah, pods)
        events = _collect_broadcasts(monkeypatch)

        r = await _reset_draft(client, tid, did2, ah, force=False)
        assert r.status_code == 200
        assert (tid, "draft_reset", {"draft_id": did2}) in events
        assert not any(event == "status_changed" for _, event, _ in events)


async def _swap(client: AsyncClient, tid: str, did: str, ah: dict, pod_id: str, cube_id: str):
    return await client.patch(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}",
        json={"cube_id": cube_id},
        headers=ah,
    )


async def _setup_swap(client: AsyncClient):
    """Two pods with cubes A and B, cubes C and D free.

    Returns (tid, did, ah, pod1, pod2, free cube ids).
    """
    tid, did, ah, pods = await _setup(client, 16, num_cubes=4)
    assert len(pods) == 2
    pod1, pod2 = pods
    t = await client.get(f"/tournaments/{tid}", headers=ah)
    all_cubes = [c["cube_id"] for c in t.json()["cubes"]]
    assert len(all_cubes) == 4
    free = [c for c in all_cubes if c not in (pod1["cube_id"], pod2["cube_id"])]
    assert len(free) == 2
    return tid, did, ah, pod1, pod2, free


async def _pod_timers(client: AsyncClient, tid: str, did: str) -> list[tuple]:
    drafts = await _drafts(client, tid)
    draft = next(d for d in drafts if d["id"] == did)
    return [(p["timer_ends_at"], p["timer_paused_remaining"]) for p in draft["pods"]]


async def _start_and_pause_timers(client: AsyncClient, tid: str, ah: dict, pods: list[dict]):
    """Running timer on the first pod, paused timer on the second."""
    for pod in pods[:2]:
        r = await client.post(
            f"/tournaments/{tid}/pods/{pod['id']}/timer", json={"minutes": 30}, headers=ah
        )
        assert r.status_code == 200, r.text
    r = await client.post(f"/tournaments/{tid}/pods/{pods[1]['id']}/timer/pause", headers=ah)
    assert r.status_code == 200, r.text


class TestStaleTimers:
    async def test_next_draft_clears_timers_of_finished_draft(self, client):
        tid, did, ah, pods = await _setup(client)
        assert len(pods) >= 2
        for _ in range(3):
            for pod in pods:
                await _pair(client, tid, did, ah, pod["id"])
            await _simulate(client, tid, ah)
        # Timers of the last round are still on the pods (pairing clears them)
        await _start_and_pause_timers(client, tid, ah, pods)
        timers = await _pod_timers(client, tid, did)
        assert timers[0][0] is not None and timers[1][1] is not None

        draft2 = await client.post(
            f"/tournaments/{tid}/drafts", json={"skip_photo_check": True}, headers=ah
        )
        assert draft2.status_code == 201, draft2.text

        assert await _pod_timers(client, tid, did) == [(None, None)] * len(pods)

    async def test_draft_reset_clears_timers_of_reactivated_draft(self, client):
        tid, did, ah, pods = await _setup(client)
        did2 = await _finish_draft_and_start_next(client, tid, did, ah, pods)
        # Timers on the finished draft, e.g. set by mistake on the old pods
        await _start_and_pause_timers(client, tid, ah, pods)
        timers = await _pod_timers(client, tid, did)
        assert timers[0][0] is not None and timers[1][1] is not None

        r = await _reset_draft(client, tid, did2, ah, force=False)
        assert r.status_code == 200, r.text

        assert await _pod_timers(client, tid, did) == [(None, None)] * len(pods)


class TestSwapCube:
    async def test_swap_to_unused_cube(self, client):
        tid, did, ah, pod1, pod2, free = await _setup_swap(client)

        r = await _swap(client, tid, did, ah, pod1["id"], free[0])
        assert r.status_code == 200
        pods = {p["id"]: p for p in r.json()["pods"]}
        assert pods[pod1["id"]]["cube_id"] == free[0]
        assert pods[pod2["id"]]["cube_id"] == pod2["cube_id"]
        assert r.json()["id"] == did

        draft = await client.get(f"/tournaments/{tid}/drafts/{did}", headers=ah)
        pods = {p["id"]: p for p in draft.json()["pods"]}
        assert pods[pod1["id"]]["cube_id"] == free[0]
        assert [p["tournament_player_id"] for p in pods[pod1["id"]]["players"]] == [
            p["tournament_player_id"] for p in pod1["players"]
        ]

    async def test_swap_with_other_pod_exchanges(self, client):
        tid, did, ah, pod1, pod2, free = await _setup_swap(client)

        r = await _swap(client, tid, did, ah, pod1["id"], pod2["cube_id"])
        assert r.status_code == 200
        pods = {p["id"]: p for p in r.json()["pods"]}
        assert (pods[pod1["id"]]["cube_id"], pods[pod2["id"]]["cube_id"]) == (
            pod2["cube_id"],
            pod1["cube_id"],
        )

    async def test_cube_of_other_tournament_rejected(self, client):
        tid, did, ah, pod1, pod2, free = await _setup_swap(client)
        cube = await client.post("/cubes", json={"name": "Fremder Cube"}, headers=ah)
        assert cube.status_code == 201, cube.text

        r = await _swap(client, tid, did, ah, pod1["id"], cube.json()["id"])
        assert r.status_code == 400
        assert r.json()["detail"] == "Cube gehört nicht zu diesem Turnier"
        draft = await client.get(f"/tournaments/{tid}/drafts/{did}", headers=ah)
        pods = {p["id"]: p for p in draft.json()["pods"]}
        assert pods[pod1["id"]]["cube_id"] == pod1["cube_id"]

    async def test_swap_keeps_results(self, client):
        tid, did, ah, pod1, pod2, free = await _setup_swap(client)
        await _pair(client, tid, did, ah, pod1["id"])
        await _simulate(client, tid, ah)
        matches_before = await _matches(client, tid, did)
        points_before = {
            pid: p["match_points"] for pid, p in (await _players(client, tid, ah)).items()
        }
        assert any(points_before.values())

        r = await _swap(client, tid, did, ah, pod1["id"], free[0])
        assert r.status_code == 200
        assert await _matches(client, tid, did) == matches_before
        assert {
            pid: p["match_points"] for pid, p in (await _players(client, tid, ah)).items()
        } == points_before
        assert await _standings(client, tid) == points_before

    async def test_same_cube_is_noop(self, client, monkeypatch):
        tid, did, ah, pod1, pod2, free = await _setup_swap(client)
        events = _collect_broadcasts(monkeypatch)

        r = await _swap(client, tid, did, ah, pod1["id"], pod1["cube_id"])
        assert r.status_code == 200
        pods = {p["id"]: p for p in r.json()["pods"]}
        assert pods[pod1["id"]]["cube_id"] == pod1["cube_id"]
        assert pods[pod2["id"]]["cube_id"] == pod2["cube_id"]
        assert events == []

    async def test_next_draft_counts_new_cube_as_used(self, client):
        tid, did, ah, pod1, pod2, free = await _setup_swap(client)
        cube_a, cube_b = pod1["cube_id"], pod2["cube_id"]
        cube_c, cube_d = free

        r = await _swap(client, tid, did, ah, pod1["id"], cube_c)
        assert r.status_code == 200
        did2 = await _finish_draft_and_start_next(client, tid, did, ah, [pod1, pod2])

        draft2 = (await client.get(f"/tournaments/{tid}/drafts/{did2}", headers=ah)).json()
        assert {p["cube_id"] for p in draft2["pods"]} == {cube_a, cube_d}
        assert cube_b not in {p["cube_id"] for p in draft2["pods"]}

    async def test_foreign_tournament_is_404(self, client):
        tid, did, ah, pod1, pod2, free = await _setup_swap(client)
        other = await client.post(
            "/test/tournament",
            json={"num_players": 8, "num_cubes": 1, "seed": 8},
            headers=ah,
        )
        assert other.status_code == 201
        other_tid = other.json()["tournament_id"]

        r = await _swap(client, other_tid, did, ah, pod1["id"], free[0])
        assert r.status_code == 404
        assert r.json()["detail"] == "Pod not found"
        draft = await client.get(f"/tournaments/{tid}/drafts/{did}", headers=ah)
        pods = {p["id"]: p for p in draft.json()["pods"]}
        assert pods[pod1["id"]]["cube_id"] == pod1["cube_id"]

    async def test_requires_admin(self, client):
        tid, did, ah, pod1, pod2, free = await _setup_swap(client)
        login = await client.post(
            "/auth/login", json={"username": "Spieler 1", "password": "test"}
        )
        assert login.status_code == 200
        ph = {"Authorization": f"Bearer {login.json()['access_token']}"}

        r = await _swap(client, tid, did, ph, pod1["id"], free[0])
        assert r.status_code == 403

    async def test_broadcasts_pod_changed(self, client, monkeypatch):
        tid, did, ah, pod1, pod2, free = await _setup_swap(client)
        events = _collect_broadcasts(monkeypatch)

        r = await _swap(client, tid, did, ah, pod1["id"], pod2["cube_id"])
        assert r.status_code == 200
        assert events == [(tid, "pod_changed", {"draft_id": did, "pod_id": pod1["id"]})]
