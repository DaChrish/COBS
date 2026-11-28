"""A player who drops out of the tournament gets no further swiss pairings.

Otherwise their opponent sits in front of an empty chair.
"""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import delete

from cobs.models.photo import DraftPhoto
from tests.conftest import PW

pytestmark = pytest.mark.asyncio


async def _setup(client: AsyncClient, num_players: int):
    """Test tournament with one draft. Returns (tid, did, ah, pods by pod_number)."""
    admin = await client.post(
        "/auth/admin/setup", json={"username": "admin", "password": PW}
    )
    ah = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    resp = await client.post(
        "/test/tournament",
        json={"num_players": num_players, "num_cubes": 2, "seed": 7},
        headers=ah,
    )
    assert resp.status_code == 201, resp.text
    tid = resp.json()["tournament_id"]
    draft_resp = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    assert draft_resp.status_code == 201, draft_resp.text
    did = draft_resp.json()["id"]
    pods = await _pods(client, tid, ah)
    return tid, did, ah, pods


async def _pods(client, tid, ah):
    drafts = await client.get(f"/tournaments/{tid}/drafts", headers=ah)
    return sorted(drafts.json()[0]["pods"], key=lambda p: p["pod_number"])


def _player_ids(pod) -> list[str]:
    return [p["tournament_player_id"] for p in pod["players"]]


async def _drop(client, tid, ah, tp_id):
    r = await client.patch(f"/tournaments/{tid}/players/{tp_id}/drop", headers=ah)
    assert r.status_code == 200, r.text


async def _pair_all(client, tid, did, ah, skip_photo_check=True):
    return await client.post(
        f"/tournaments/{tid}/drafts/{did}/pairings",
        json={"skip_photo_check": skip_photo_check}, headers=ah,
    )


async def _pair_pod(client, tid, did, ah, pod_id, skip_photo_check=True):
    return await client.post(
        f"/tournaments/{tid}/drafts/{did}/pods/{pod_id}/pairings",
        json={"skip_photo_check": skip_photo_check}, headers=ah,
    )


async def _list(client, tid, did):
    resp = await client.get(f"/tournaments/{tid}/drafts/{did}/matches")
    assert resp.status_code == 200
    return resp.json()


async def _resolve_open(client, tid, did, ah):
    """Player 1 wins every open match 2-0."""
    for m in await _list(client, tid, did):
        if not m["reported"]:
            r = await client.post(
                f"/tournaments/{tid}/drafts/{did}/matches/{m['id']}/resolve",
                json={"player1_wins": 2, "player2_wins": 0},
                headers=ah,
            )
            assert r.status_code == 200


def _round(matches, swiss_round, pod_id=None):
    return [
        m for m in matches
        if m["swiss_round"] == swiss_round and (pod_id is None or m["pod_id"] == pod_id)
    ]


def _ids_in(matches) -> list[str]:
    ids = []
    for m in matches:
        ids.append(m["player1_id"])
        if m["player2_id"]:
            ids.append(m["player2_id"])
    return ids


async def _round_one_then_drop(client, num_drops: int):
    """8-player pod, round 1 reported (player 1 wins), then the losers of the first matches drop."""
    tid, did, ah, pods = await _setup(client, 8)
    assert [p["pod_size"] for p in pods] == [8]
    r = await _pair_all(client, tid, did, ah)
    assert r.status_code == 201, r.text
    await _resolve_open(client, tid, did, ah)
    round1 = sorted(_round(await _list(client, tid, did), 1), key=lambda m: m["table_number"])
    dropped = [m["player2_id"] for m in round1[:num_drops]]
    for tp_id in dropped:
        await _drop(client, tid, ah, tp_id)
    return tid, did, ah, pods, round1, dropped


async def test_dropped_player_is_not_paired_in_the_next_round(client: AsyncClient):
    # Pod mit 8, Runde 1 gemeldet, ein Spieler droppt, Runde 2: der Gedroppte kommt in keinem Match der Runde 2 vor
    tid, did, ah, _, _, dropped = await _round_one_then_drop(client, 1)

    r = await _pair_all(client, tid, did, ah)
    assert r.status_code == 201, r.text

    round2 = _round(r.json(), 2)
    assert round2
    assert dropped[0] not in _ids_in(round2)


async def test_odd_number_after_a_drop_gives_one_bye(client: AsyncClient):
    # dieselbe Lage: Runde 2 hat 3 Matches und genau 1 Freilos, 7 verschiedene Spieler, das Freilos zählt 3 Punkte
    tid, did, ah, pods, _, dropped = await _round_one_then_drop(client, 1)
    before = {
        s["player_id"]: s["match_points"]
        for s in (await client.get(f"/tournaments/{tid}/standings")).json()
    }

    r = await _pair_all(client, tid, did, ah)
    assert r.status_code == 201, r.text

    round2 = _round(r.json(), 2)
    byes = [m for m in round2 if m["is_bye"]]
    assert len(byes) == 1
    assert len([m for m in round2 if not m["is_bye"]]) == 3
    players = _ids_in(round2)
    assert len(players) == 7
    assert sorted(players) == sorted(set(_player_ids(pods[0])) - set(dropped))

    bye = byes[0]
    assert bye["reported"] is True
    assert (bye["player1_wins"], bye["player2_wins"]) == (2, 0)
    after = {
        s["player_id"]: s["match_points"]
        for s in (await client.get(f"/tournaments/{tid}/standings")).json()
    }
    assert after[bye["player1_id"]] == before[bye["player1_id"]] + 3


async def test_points_against_a_dropped_player_still_count(client: AsyncClient, monkeypatch):
    # wer in Runde 1 gegen den später Gedroppten gewonnen hat, geht mit 3 Pod-Punkten in Runde 2
    from cobs.routes import matches as matches_routes

    tid, did, ah, _, round1, dropped = await _round_one_then_drop(client, 1)
    winner = round1[0]["player1_id"]

    seen: list[list[dict]] = []
    original = matches_routes.generate_swiss_pairings

    def spy(players, *args, **kwargs):
        seen.append(players)
        return original(players, *args, **kwargs)

    monkeypatch.setattr(matches_routes, "generate_swiss_pairings", spy)

    r = await _pair_all(client, tid, did, ah)
    assert r.status_code == 201, r.text

    points = {p["id"]: p["match_points"] for p in seen[0]}
    assert dropped[0] not in points
    assert points[winner] == 3


async def test_two_drops_keep_an_even_pod_without_a_bye(client: AsyncClient):
    # zwei Spieler droppen: 3 Matches, kein Freilos
    tid, did, ah, _, _, dropped = await _round_one_then_drop(client, 2)

    r = await _pair_all(client, tid, did, ah)
    assert r.status_code == 201, r.text

    round2 = _round(r.json(), 2)
    assert len(round2) == 3
    assert not any(m["is_bye"] for m in round2)
    players = _ids_in(round2)
    assert len(set(players)) == 6
    assert not set(players) & set(dropped)


async def test_drop_before_the_first_pairings(client: AsyncClient):
    # ein Spieler droppt vor Runde 1: kein Fehler, 7 aktive Spieler je genau einmal, ein Freilos, niemand gegen den Gedroppten
    tid, did, ah, pods = await _setup(client, 8)
    # Drop a seat from the middle so the seat numbers have a gap
    middle = next(p for p in pods[0]["players"] if p["seat_number"] == 3)
    await _drop(client, tid, ah, middle["tournament_player_id"])

    r = await _pair_all(client, tid, did, ah)
    assert r.status_code == 201, r.text

    round1 = _round(r.json(), 1)
    players = _ids_in(round1)
    assert sorted(players) == sorted(set(_player_ids(pods[0])) - {middle["tournament_player_id"]})
    assert len([m for m in round1 if m["is_bye"]]) == 1
    assert len([m for m in round1 if not m["is_bye"]]) == 3
    for m in round1:
        assert m["player1_id"] != m["player2_id"]


async def test_dropped_player_without_photos_does_not_block_pairings(client: AsyncClient, db_session):
    # alle außer dem Gedroppten haben POOL und DECK: Pairings werden erzeugt (ohne skip_photo_check)
    tid, did, ah, pods = await _setup(client, 8)
    r = await client.post(
        f"/test/tournaments/{tid}/simulate-photos", json={"incomplete": False}, headers=ah,
    )
    assert r.status_code == 200, r.text
    gone = pods[0]["players"][0]["tournament_player_id"]
    await db_session.execute(
        delete(DraftPhoto).where(DraftPhoto.tournament_player_id == uuid.UUID(gone))
    )
    await db_session.commit()
    await _drop(client, tid, ah, gone)

    r = await _pair_all(client, tid, did, ah, skip_photo_check=False)
    assert r.status_code == 201, r.text
    assert gone not in _ids_in(r.json())


async def test_active_player_without_photos_still_blocks_pairings(client: AsyncClient, db_session):
    # Gegenprobe: fehlt einem aktiven Spieler ein Foto, bleibt es bei 400
    tid, did, ah, pods = await _setup(client, 8)
    r = await client.post(
        f"/test/tournaments/{tid}/simulate-photos", json={"incomplete": False}, headers=ah,
    )
    assert r.status_code == 200, r.text
    gone = pods[0]["players"][0]["tournament_player_id"]
    missing = pods[0]["players"][1]["tournament_player_id"]
    await db_session.execute(
        delete(DraftPhoto).where(
            DraftPhoto.tournament_player_id.in_([uuid.UUID(gone), uuid.UUID(missing)])
        )
    )
    await db_session.commit()
    await _drop(client, tid, ah, gone)

    r = await _pair_all(client, tid, did, ah, skip_photo_check=False)
    assert r.status_code == 400
    assert "1 player(s)" in r.json()["detail"]
    r = await _pair_pod(client, tid, did, ah, pods[0]["id"], skip_photo_check=False)
    assert r.status_code == 400
    assert "1 player(s)" in r.json()["detail"]


async def test_single_pod_pairing_skips_dropped_players_too(client: AsyncClient, db_session):
    # dieselbe Regel über die Route für einen einzelnen Pod
    tid, did, ah, pods = await _setup(client, 8)
    pod_id = pods[0]["id"]
    r = await client.post(
        f"/test/tournaments/{tid}/simulate-photos", json={"incomplete": False}, headers=ah,
    )
    assert r.status_code == 200, r.text
    early = pods[0]["players"][0]["tournament_player_id"]
    await db_session.execute(
        delete(DraftPhoto).where(DraftPhoto.tournament_player_id == uuid.UUID(early))
    )
    await db_session.commit()
    await _drop(client, tid, ah, early)

    # Round 1: the dropped player has no photos and still does not block
    r = await _pair_pod(client, tid, did, ah, pod_id, skip_photo_check=False)
    assert r.status_code == 201, r.text
    round1 = _round(r.json(), 1)
    assert early not in _ids_in(round1)
    assert len([m for m in round1 if m["is_bye"]]) == 1

    # Round 2 after a second drop: 6 active players, 3 matches, no bye
    await _resolve_open(client, tid, did, ah)
    late = next(m["player2_id"] for m in round1 if not m["is_bye"])
    await _drop(client, tid, ah, late)
    r = await _pair_pod(client, tid, did, ah, pod_id)
    assert r.status_code == 201, r.text
    round2 = _round(r.json(), 2)
    assert len(round2) == 3
    assert not any(m["is_bye"] for m in round2)
    assert not {early, late} & set(_ids_in(round2))


async def test_pod_with_only_dropped_players_creates_no_matches(client: AsyncClient):
    # alle Spieler eines Pods gedroppt: Antwort ist kein Fehler, für diesen Pod entstehen keine Matches
    tid, did, ah, pods = await _setup(client, 16)
    assert [p["pod_size"] for p in pods] == [8, 8]
    for tp_id in _player_ids(pods[0]):
        await _drop(client, tid, ah, tp_id)

    r = await _pair_all(client, tid, did, ah)
    assert r.status_code == 201, r.text
    assert _round(r.json(), 1, pods[0]["id"]) == []
    assert len(_round(r.json(), 1, pods[1]["id"])) == 4

    r = await _pair_pod(client, tid, did, ah, pods[0]["id"])
    assert r.status_code == 201, r.text
    assert r.json() == []


async def test_table_numbers_stay_in_the_pods_range_after_a_drop(client: AsyncClient):
    # zwei Pods zu 8, im ersten droppt ein Spieler: Pod 1 nutzt Tische aus 1..4, Pod 2 weiter 5..8
    tid, did, ah, pods = await _setup(client, 16)
    assert [p["pod_size"] for p in pods] == [8, 8]
    r = await _pair_all(client, tid, did, ah)
    assert r.status_code == 201, r.text
    await _resolve_open(client, tid, did, ah)
    loser = next(
        m["player2_id"] for m in _round(await _list(client, tid, did), 1, pods[0]["id"])
    )
    await _drop(client, tid, ah, loser)

    r = await _pair_all(client, tid, did, ah)
    assert r.status_code == 201, r.text

    def tables(pod_id):
        return sorted(
            m["table_number"] for m in _round(r.json(), 2, pod_id) if not m["is_bye"]
        )

    assert tables(pods[0]["id"]) == [1, 2, 3]
    assert tables(pods[1]["id"]) == [5, 6, 7, 8]



async def test_drop_broadcasts_player_dropped(client: AsyncClient, monkeypatch):
    # nach dem Drop erfahren Hub, Draft-Seite und Admin per Live-Event davon
    from cobs.logic.ws_manager import manager

    events: list[tuple[str, str, dict | None]] = []

    async def fake_broadcast(tournament_id: str, event: str, data: dict | None = None):
        events.append((tournament_id, event, data))

    monkeypatch.setattr(manager, "broadcast", fake_broadcast)

    tid, _, ah, pods = await _setup(client, 8)
    tp_id = _player_ids(pods[0])[0]
    await _drop(client, tid, ah, tp_id)

    assert ("player_dropped", {"tournament_player_id": tp_id}) in [(e, d) for _, e, d in events]
    assert (tid, "player_dropped") in [(t, e) for t, e, _ in events]
