"""Table numbers are assigned when pairings are created and stored on the match.

Players sit down by this number, so it must not change during a round.
"""

import pytest
from httpx import AsyncClient

from tests.conftest import NAMES, PW

pytestmark = pytest.mark.asyncio


async def _setup(client: AsyncClient, num_players: int):
    """Tournament with players and one draft. Returns (tid, did, ah, tokens, pods by pod_number)."""
    admin = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    ah = {"Authorization": f"Bearer {admin.json()['access_token']}"}

    c1 = await client.post("/cubes", json={"name": "C1"}, headers=ah)
    c2 = await client.post("/cubes", json={"name": "C2"}, headers=ah)
    c3 = await client.post("/cubes", json={"name": "C3"}, headers=ah)
    t = await client.post(
        "/tournaments",
        json={
            "name": "TableTest",
            "cube_ids": [c1.json()["id"], c2.json()["id"], c3.json()["id"]],
        },
        headers=ah,
    )
    tid = t.json()["id"]
    code = t.json()["join_code"]
    await client.patch(f"/tournaments/{tid}", json={"status": "VOTING"}, headers=ah)

    tokens = {}
    for i in range(num_players):
        j = await client.post(
            "/tournaments/join",
            json={"join_code": code, "username": f"p{i}", "password": PW, **NAMES},
        )
        tokens[f"p{i}"] = {"Authorization": f"Bearer {j.json()['access_token']}"}

    draft_resp = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    assert draft_resp.status_code == 201, draft_resp.text
    did = draft_resp.json()["id"]

    drafts = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
    pods = sorted(drafts.json()[0]["pods"], key=lambda p: p["pod_number"])
    return tid, did, ah, tokens, pods


async def _pair_all(client, tid, did, ah):
    resp = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pairings",
        json={"skip_photo_check": True}, headers=ah,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _pair_pod(client, tid, did, ah, pod_id):
    resp = await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": True}, headers=ah,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _list(client, tid, did):
    resp = await client.get(f"/tournaments/{tid}/drafts/{did}/matches")
    assert resp.status_code == 200
    return resp.json()


async def _resolve_open(client, tid, did, ah):
    for m in await _list(client, tid, did):
        if not m["reported"]:
            r = await client.post(
                f"/tournaments/{tid}/drafts/{did}/matches/{m['id']}/resolve",
                json={"player1_wins": 2, "player2_wins": 0},
                headers=ah,
            )
            assert r.status_code == 200


def _tables(matches, pod_id, swiss_round=1):
    return [
        m["table_number"]
        for m in matches
        if m["pod_id"] == pod_id and m["swiss_round"] == swiss_round and not m["is_bye"]
    ]


async def test_matches_get_table_numbers_in_pairing_order(client: AsyncClient, monkeypatch):
    # ein Pod mit 8 Spielern: vier Matches mit table_number 1..4, alle verschieden
    from cobs.routes import matches as matches_routes

    produced = []
    original = matches_routes.generate_swiss_pairings

    def spy(*args, **kwargs):
        result = original(*args, **kwargs)
        produced.extend(result.pairings)
        return result

    monkeypatch.setattr(matches_routes, "generate_swiss_pairings", spy)

    tid, did, ah, _, pods = await _setup(client, 8)
    assert len(pods) == 1
    matches = await _pair_pod(client, tid, did, ah, pods[0]["id"])

    assert sorted(m["table_number"] for m in matches) == [1, 2, 3, 4]
    # Table n belongs to the n-th pairing the algorithm produced
    by_players = {(m["player1_id"], m["player2_id"]): m["table_number"] for m in matches}
    assert [by_players[(p.player1_id, p.player2_id)] for p in produced] == [1, 2, 3, 4]


async def test_second_pod_starts_after_first_pods_tables(client: AsyncClient):
    # 16 Spieler, zwei Pods zu 8: Pod 1 hat 1..4, Pod 2 hat 5..8
    tid, did, ah, _, pods = await _setup(client, 16)
    assert [p["pod_size"] for p in pods] == [8, 8]
    matches = await _pair_all(client, tid, did, ah)

    assert sorted(_tables(matches, pods[0]["id"])) == [1, 2, 3, 4]
    assert sorted(_tables(matches, pods[1]["id"])) == [5, 6, 7, 8]


async def test_bye_has_no_table_number(client: AsyncClient):
    # ungerade Pod-Größe: das Freilos hat table_number None, die übrigen Matches beginnen am Anfang des Bereichs
    tid, did, ah, _, pods = await _setup(client, 15)
    assert sorted(p["pod_size"] for p in pods) == [7, 8]
    matches = await _pair_all(client, tid, did, ah)

    byes = [m for m in matches if m["is_bye"]]
    assert len(byes) == 1
    assert byes[0]["table_number"] is None

    start = 1
    for pod in pods:
        tables = _tables(matches, pod["id"])
        count = pod["pod_size"] // 2
        assert sorted(tables) == list(range(start, start + count))
        start += count
    assert start == 1 + 4 + 3


async def test_table_numbers_do_not_change_when_a_result_is_reported(client: AsyncClient):
    # Nummern merken, ein Ergebnis melden und eines per Admin korrigieren, Liste neu holen: dieselbe Zuordnung Match → Tisch,
    # und die Liste kommt in derselben Reihenfolge
    tid, did, ah, tokens, pods = await _setup(client, 16)
    await _pair_all(client, tid, did, ah)
    before = await _list(client, tid, did)
    tables_before = {m["id"]: m["table_number"] for m in before}

    # A player-reported, confirmed result in the middle of pod 1
    reported = next(m for m in before if m["table_number"] == 2)
    for username in (reported["player1_username"], reported["player2_username"]):
        r = await client.post(
            f"/tournaments/{tid}/drafts/{did}/matches/{reported['id']}/report",
            json={"player1_wins": 2, "player2_wins": 1},
            headers=tokens[username],
        )
        assert r.status_code == 200
        assert r.json()["table_number"] == 2
    # An admin correction in pod 2
    corrected = next(m for m in before if m["table_number"] == 6)
    r = await client.post(
        f"/tournaments/{tid}/drafts/{did}/matches/{corrected['id']}/resolve",
        json={"player1_wins": 0, "player2_wins": 2},
        headers=ah,
    )
    assert r.status_code == 200
    assert r.json()["table_number"] == 6

    after = await _list(client, tid, did)
    assert {m["id"]: m["table_number"] for m in after} == tables_before
    assert [m["id"] for m in after] == [m["id"] for m in before]


async def test_next_swiss_round_reuses_the_pods_table_range(client: AsyncClient):
    # Runde 2 desselben Pods nutzt wieder den Bereich des Pods
    tid, did, ah, _, pods = await _setup(client, 16)
    await _pair_all(client, tid, did, ah)
    await _resolve_open(client, tid, did, ah)
    matches = await _pair_all(client, tid, did, ah)

    assert sorted(_tables(matches, pods[0]["id"], swiss_round=2)) == [1, 2, 3, 4]
    assert sorted(_tables(matches, pods[1]["id"], swiss_round=2)) == [5, 6, 7, 8]


async def test_single_pod_pairing_uses_the_same_numbers_as_all_pods_pairing(client: AsyncClient):
    # Pairings für Pod 2 einzeln erzeugt: Nummern 5..8, nicht 1..4
    tid, did, ah, _, pods = await _setup(client, 16)
    matches = await _pair_pod(client, tid, did, ah, pods[1]["id"])

    assert sorted(_tables(matches, pods[1]["id"])) == [5, 6, 7, 8]
    # Pod 1 has no pairings yet; generating them later still yields 1..4
    matches = await _pair_pod(client, tid, did, ah, pods[0]["id"])
    assert sorted(_tables(matches, pods[0]["id"])) == [1, 2, 3, 4]


async def test_match_list_order_is_fully_determined(client: AsyncClient):
    # die Liste ist nach (swiss_round, Pod, table_number) sortiert, Freilose am Ende ihres Pods
    tid, did, ah, _, pods = await _setup(client, 15)
    await _pair_all(client, tid, did, ah)
    await _resolve_open(client, tid, did, ah)
    await _pair_all(client, tid, did, ah)

    matches = await _list(client, tid, did)
    pod_number = {p["id"]: p["pod_number"] for p in pods}
    keys = [
        (
            m["swiss_round"],
            pod_number[m["pod_id"]],
            m["table_number"] is None,
            m["table_number"] or 0,
        )
        for m in matches
    ]
    assert keys == sorted(keys)
    assert len(matches) == 2 * (4 + 4)  # per round: 4 matches in the 8-pod, 3 + bye in the 7-pod
    # Every bye sits at the end of its (round, pod) block
    for i, m in enumerate(matches):
        if m["is_bye"] and i + 1 < len(matches):
            nxt = matches[i + 1]
            assert (nxt["swiss_round"], nxt["pod_id"]) != (m["swiss_round"], m["pod_id"])


async def test_pdfs_use_the_stored_table_numbers(client: AsyncClient, monkeypatch):
    # Pairings-PDF und Ergebnis-PDF im Export nennen dieselben Tische wie die Match-Liste
    from cobs.routes import export as export_routes
    from cobs.routes import matches as matches_routes

    captured: dict[str, list] = {}

    def fake_pairings_pdf(name, label, pods_data):
        captured["pairings"] = pods_data
        return b"%PDF"

    def fake_results_pdf(name, label, pods_data):
        captured.setdefault("results", []).append(pods_data)
        return b"%PDF"

    monkeypatch.setattr(matches_routes, "generate_pairings_pdf", fake_pairings_pdf)
    monkeypatch.setattr(export_routes, "generate_results_pdf", fake_results_pdf)

    tid, did, ah, _, pods = await _setup(client, 15)
    # Only pod 2 gets pairings, so a running count would start at 1
    await _pair_pod(client, tid, did, ah, pods[1]["id"])
    matches = await _list(client, tid, did)
    expected = {
        (m["player1_username"], m["player2_username"]): m["table_number"]
        for m in matches if not m["is_bye"]
    }
    start = 1 + pods[0]["pod_size"] // 2
    assert sorted(expected.values()) == list(range(start, start + pods[1]["pod_size"] // 2))

    r = await client.get(f"/tournaments/{tid}/drafts/{did}/pairings/pdf", headers=ah)
    assert r.status_code == 200
    r = await client.get(f"/tournaments/{tid}/drafts/{did}/export", headers=ah)
    assert r.status_code == 200

    for pods_data in [captured["pairings"], *captured["results"]]:
        rows = [row for pod in pods_data for row in pod["matches"]]
        assert {(row["player1"], row["player2"]): row["table"] for row in rows} == expected
        assert [row["table"] for row in rows] == sorted(row["table"] for row in rows)
