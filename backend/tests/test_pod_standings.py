from httpx import AsyncClient

from tests.test_rescue import _pair, _players, _setup, _simulate


async def _pod_standings(client: AsyncClient, tid: str, did: str) -> list[dict]:
    r = await client.get(f"/tournaments/{tid}/drafts/{did}/standings")
    assert r.status_code == 200, r.text
    return r.json()


async def _drop(client: AsyncClient, tid: str, ah: dict, tp_id: str) -> None:
    r = await client.patch(f"/tournaments/{tid}/players/{tp_id}/drop", headers=ah)
    assert r.status_code == 200, r.text


async def _reset_round(client: AsyncClient, tid: str, did: str, ah: dict, pod_id: str) -> None:
    r = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/reset-round",
        json={"force": True},
        headers=ah,
    )
    assert r.status_code == 200, r.text


def _seat_order(pod: dict) -> list[str]:
    return [pp["tournament_player_id"] for pp in sorted(pod["players"], key=lambda p: p["seat_number"])]


class TestPodStandings:
    async def test_public_and_one_table_per_pod(self, client):
        tid, did, ah, pods = await _setup(client)
        assert len(pods) == 2
        await _pair(client, tid, did, ah, pods[0]["id"])
        await _simulate(client, tid, ah)

        r = await client.get(f"/tournaments/{tid}/drafts/{did}/standings")  # no auth header
        assert r.status_code == 200
        body = r.json()
        assert [p["pod_number"] for p in body] == [1, 2]
        assert [p["pod_id"] for p in body] == [pods[0]["id"], pods[1]["id"]]
        assert [p["cube_name"] for p in body] == [pods[0]["cube_name"], pods[1]["cube_name"]]
        assert {e["player_id"] for e in body[0]["entries"]} == {
            pp["tournament_player_id"] for pp in pods[0]["players"]
        }
        assert {e["player_id"] for e in body[1]["entries"]} == {
            pp["tournament_player_id"] for pp in pods[1]["players"]
        }
        assert sum(e["match_points"] for e in body[0]["entries"]) > 0
        assert all(e["match_points"] == 0 for e in body[1]["entries"])
        assert all(isinstance(e["username"], str) and e["username"] for e in body[0]["entries"])

    async def test_unreported_pod_all_rank_one_in_seat_order(self, client):
        tid, did, ah, pods = await _setup(client)
        await _pair(client, tid, did, ah, pods[0]["id"])

        body = await _pod_standings(client, tid, did)
        entries = body[0]["entries"]
        assert [e["rank"] for e in entries] == [1] * 8
        assert [e["player_id"] for e in entries] == _seat_order(pods[0])
        assert all(
            (e["omw_percent"], e["gw_percent"], e["ogw_percent"]) == (0.33, 0.33, 0.33)
            for e in entries
        )

    async def test_partial_report_does_not_count(self, client):
        tid, did, ah, pods = await _setup(client)
        round1 = await _pair(client, tid, did, ah, pods[0]["id"])
        match = next(m for m in round1 if not m["is_bye"])
        login = await client.post(
            "/auth/login", json={"username": match["player1_username"], "password": "test"}
        )
        assert login.status_code == 200
        ph = {"Authorization": f"Bearer {login.json()['access_token']}"}
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{match['id']}/report",
            json={"player1_wins": 2, "player2_wins": 0},
            headers=ph,
        )
        assert r.status_code == 200, r.text
        assert r.json()["reported"] is False

        entries = {e["player_id"]: e for e in (await _pod_standings(client, tid, did))[0]["entries"]}
        for pid in (match["player1_id"], match["player2_id"]):
            e = entries[pid]
            assert (e["match_points"], e["match_wins"], e["match_losses"], e["match_draws"]) == (0, 0, 0, 0)

    async def test_single_pod_equals_tournament_standings_with_bye(self, client):
        tid, did, ah, pods = await _setup(client, num_players=5)
        assert len(pods) == 1
        round1 = await _pair(client, tid, did, ah, pods[0]["id"])
        bye_player = next(m for m in round1 if m["is_bye"])["player1_id"]
        await _simulate(client, tid, ah)
        await _pair(client, tid, did, ah, pods[0]["id"])
        await _simulate(client, tid, ah)

        body = await _pod_standings(client, tid, did)
        pod = {e["player_id"]: e for e in body[0]["entries"]}
        tour = {e["player_id"]: e for e in (await client.get(f"/tournaments/{tid}/standings")).json()}
        keys = [
            "match_points", "match_wins", "match_losses", "match_draws", "game_wins",
            "game_losses", "omw_percent", "gw_percent", "ogw_percent",
        ]
        assert set(pod) == set(tour)
        assert {pid: [pod[pid][k] for k in keys] for pid in pod} == {
            pid: [tour[pid][k] for k in keys] for pid in pod
        }
        assert pod[bye_player]["match_points"] >= 3
        assert pod[bye_player]["match_wins"] >= 1

    async def test_only_this_drafts_matches_count(self, client):
        tid, did, ah, pods = await _setup(client)
        for _ in range(3):
            for pod in pods:
                await _pair(client, tid, did, ah, pod["id"])
            await _simulate(client, tid, ah)
        draft2 = await client.post(
            f"/tournaments/{tid}/drafts", json={"skip_photo_check": True}, headers=ah
        )
        assert draft2.status_code == 201, draft2.text
        did2 = draft2.json()["id"]
        pods2 = sorted(draft2.json()["pods"], key=lambda p: p["pod_number"])
        await _pair(client, tid, did2, ah, pods2[0]["id"])

        # Draft 1 left points on the players
        assert any(p["match_points"] > 0 for p in (await _players(client, tid, ah)).values())

        r = await client.get(f"/tournaments/{tid}/drafts/{did2}/standings")
        assert r.status_code == 200
        assert all(
            e["match_points"] == 0 and e["match_wins"] == 0 for p in r.json() for e in p["entries"]
        )
        assert all(e["omw_percent"] == 0.33 for p in r.json() for e in p["entries"])

    async def test_dropped_player_stays_and_is_not_sorted_last(self, client):
        tid, did, ah, pods = await _setup(client)
        assert pods[0]["pod_size"] == 8
        round1 = await _pair(client, tid, did, ah, pods[0]["id"])
        assert len(round1) == 4 and not any(m["is_bye"] for m in round1)
        for m in round1:
            r = await client.post(
                f"/tournaments/{tid}/drafts/{did}/matches/{m['id']}/resolve",
                json={"player1_wins": 2, "player2_wins": 0},
                headers=ah,
            )
            assert r.status_code == 200, r.text
        winner = round1[0]["player1_id"]
        await _drop(client, tid, ah, winner)

        entries = (await _pod_standings(client, tid, did))[0]["entries"]
        w = next(e for e in entries if e["player_id"] == winner)
        assert w["dropped"] is True
        assert (w["match_points"], w["match_wins"], w["game_wins"], w["game_losses"]) == (3, 1, 2, 0)
        assert w["rank"] == 1
        assert [e["rank"] for e in entries] == [1, 1, 1, 1, 5, 5, 5, 5]
        assert len(entries) == 8
        assert sum(e["dropped"] for e in entries) == 1

    async def test_player_without_match_in_pod(self, client):
        tid, did, ah, pods = await _setup(client)
        dropped_id = pods[0]["players"][0]["tournament_player_id"]
        await _drop(client, tid, ah, dropped_id)
        round1 = await _pair(client, tid, did, ah, pods[0]["id"])
        assert len(round1) == 4
        bye = next(m for m in round1 if m["is_bye"])
        assert all(dropped_id not in (m["player1_id"], m["player2_id"]) for m in round1)

        entries = (await _pod_standings(client, tid, did))[0]["entries"]
        assert len(entries) == 8
        d = next(e for e in entries if e["player_id"] == dropped_id)
        assert d["dropped"] is True
        assert (d["match_points"], d["match_wins"], d["match_losses"], d["match_draws"]) == (0, 0, 0, 0)
        assert (d["omw_percent"], d["gw_percent"], d["ogw_percent"]) == (0.33, 0.33, 0.33)
        others = [e for e in entries if e["match_points"] == 0 and e["player_id"] != dropped_id]
        assert len(others) == 6 and all(e["rank"] == d["rank"] == 2 for e in others)
        b = next(e for e in entries if e["player_id"] == bye["player1_id"])
        assert (b["rank"], b["match_points"], b["match_wins"]) == (1, 3, 1)

    async def test_round_reset_restores_previous_table(self, client):
        tid, did, ah, pods = await _setup(client)
        pod1 = pods[0]["id"]
        await _pair(client, tid, did, ah, pod1)
        await _simulate(client, tid, ah)
        t1 = (await _pod_standings(client, tid, did))[0]
        await _pair(client, tid, did, ah, pod1)
        await _simulate(client, tid, ah)
        assert (await _pod_standings(client, tid, did))[0]["entries"] != t1["entries"]

        await _reset_round(client, tid, did, ah, pod1)
        assert (await _pod_standings(client, tid, did))[0]["entries"] == t1["entries"]

    async def test_foreign_tournament_is_404(self, client):
        tid, did, ah, pods = await _setup(client)
        other = await client.post(
            "/test/tournament",
            json={"num_players": 8, "num_cubes": 2, "seed": 3},
            headers=ah,
        )
        assert other.status_code == 201, other.text
        tid2 = other.json()["tournament_id"]

        r = await client.get(f"/tournaments/{tid2}/drafts/{did}/standings")
        assert r.status_code == 404
        assert r.json()["detail"] == "Draft not found"
