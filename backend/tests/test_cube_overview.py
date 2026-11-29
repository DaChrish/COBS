"""Public cube page: usages, votes and deck photos across finished tournaments, plus ZIP."""

import csv
import io
import os
import uuid
import zipfile

import pytest
from httpx import AsyncClient
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.config import settings
from cobs.models.cube import Cube, TournamentCube
from cobs.models.draft import Draft, Pod
from cobs.models.match import Match
from cobs.models.photo import DraftPhoto, PhotoType
from cobs.models.tournament import Tournament, TournamentPlayer, TournamentStatus
from cobs.models.user import User
from cobs.models.vote import CubeVote, VoteType
from tests.casual_helpers import admin_headers, make_casual
from tests.conftest import NAMES, PW, engine

pytestmark = pytest.mark.asyncio


async def _start_tournament(
    client: AsyncClient, num_players: int = 8
) -> tuple[str, str, str, dict]:
    """Test tournament with one cube and one draft: (tid, did, cube_id, admin headers)."""
    ah = await admin_headers(client)
    r = await client.post(
        "/test/tournament",
        json={"num_players": num_players, "num_cubes": 1, "seed": 11},
        headers=ah,
    )
    assert r.status_code == 201, r.text
    tid = r.json()["tournament_id"]
    r = await client.post(f"/tournaments/{tid}/drafts", headers=ah)
    assert r.status_code == 201, r.text
    draft = r.json()
    return tid, draft["id"], draft["pods"][0]["cube_id"], ah


async def _finished_tournament_with_photos(
    client: AsyncClient, db_session: AsyncSession, num_players: int = 8
) -> tuple[str, str]:
    """A finished, non-test tournament: one draft, three rounds, photos. (tid, cube_id)."""
    tid, did, cube_id, ah = await _start_tournament(client, num_players)
    r = await client.post(
        f"/test/tournaments/{tid}/simulate-photos", json={"incomplete": False}, headers=ah
    )
    assert r.status_code == 200, r.text
    pods = (await client.get(f"/tournaments/{tid}/drafts", headers=ah)).json()[0]["pods"]
    for _ in range(3):
        for pod in pods:
            r = await client.post(
                f"/tournaments/{tid}/drafts/{did}/pods/{pod['id']}/pairings",
                json={},
                headers=ah,
            )
            assert r.status_code == 201, r.text
        r = await client.post(
            f"/test/tournaments/{tid}/simulate-results",
            json={"with_conflicts": False},
            headers=ah,
        )
        assert r.status_code == 200, r.text
    await db_session.execute(
        update(Tournament)
        .where(Tournament.id == uuid.UUID(tid))
        .values(is_test=False, status=TournamentStatus.FINISHED)
    )
    await db_session.commit()
    return tid, cube_id


async def _rename(db_session: AsyncSession, tid: str, name: str) -> None:
    await db_session.execute(
        update(Tournament).where(Tournament.id == uuid.UUID(tid)).values(name=name)
    )
    await db_session.commit()


async def _overview(client: AsyncClient, cube_id: str) -> dict:
    r = await client.get(f"/cubes/{cube_id}/overview")
    assert r.status_code == 200, r.text
    return r.json()


async def _zip(client: AsyncClient, cube_id: str) -> zipfile.ZipFile:
    r = await client.get(f"/cubes/{cube_id}/overview.zip")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip"
    return zipfile.ZipFile(io.BytesIO(r.content))


def _csv(zf: zipfile.ZipFile, name: str) -> list[list[str]]:
    raw = zf.read(name)
    assert raw.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";"))


async def _deck_photo_count(db_session: AsyncSession, tid: str) -> int:
    return (
        await db_session.execute(
            select(func.count(DraftPhoto.id))
            .join(Draft, DraftPhoto.draft_id == Draft.id)
            .where(
                Draft.tournament_id == uuid.UUID(tid),
                DraftPhoto.photo_type == PhotoType.DECK,
            )
        )
    ).scalar_one()


async def test_unknown_cube_404(client: AsyncClient):
    for path in ("overview", "overview.zip"):
        r = await client.get(f"/cubes/{uuid.uuid4()}/{path}")
        assert r.status_code == 404
        assert r.json() == {"detail": "Cube not found"}


async def test_only_finished_real_tournaments(client: AsyncClient, db_session: AsyncSession):
    tid_a, cube_id = await _finished_tournament_with_photos(client, db_session)
    await _rename(db_session, tid_a, "A")

    tid_b, _did, cube_b, _ah = await _start_tournament(client)
    assert cube_b == cube_id
    await db_session.execute(
        update(Tournament).where(Tournament.id == uuid.UUID(tid_b)).values(is_test=False)
    )
    await db_session.commit()
    await _rename(db_session, tid_b, "B")

    tid_c, cube_c = await _finished_tournament_with_photos(client, db_session)
    assert cube_c == cube_id
    await db_session.execute(
        update(Tournament).where(Tournament.id == uuid.UUID(tid_c)).values(is_test=True)
    )
    await db_session.commit()
    await _rename(db_session, tid_c, "C")

    ov = await _overview(client, cube_id)
    assert {u["tournament_id"] for u in ov["usages"]} == {tid_a}
    assert {v["tournament_id"] for v in ov["votes"]} == {tid_a}
    assert ov["decks"]
    assert all(d["tournament_name"] == "A" for d in ov["decks"])
    assert ov["totals"] == {"tournaments": 1, "pods": 1, "players": 8}
    assert ov["cube"]["id"] == cube_id
    assert set(ov["cube"]) == {
        "id", "name", "description", "notes", "image_url", "artist", "owner"
    }
    usage = ov["usages"][0]
    assert (usage["tournament_name"], usage["draft_round"], usage["pod_number"]) == ("A", 1, 1)
    assert usage["player_count"] == 8


async def test_decks_are_deck_photos_sorted_by_pod_rank(
    client: AsyncClient, db_session: AsyncSession
):
    tid, cube_id = await _finished_tournament_with_photos(client, db_session)
    ov = await _overview(client, cube_id)

    ranks = [d["rank"] for d in ov["decks"]]
    assert ranks == sorted(ranks)
    assert all(d["url"].startswith("/uploads/") for d in ov["decks"])
    assert len(ov["decks"]) == await _deck_photo_count(db_session, tid)

    did = (await client.get(f"/tournaments/{tid}/drafts")).json()[0]["id"]
    r = await client.get(f"/tournaments/{tid}/drafts/{did}/standings")
    assert r.status_code == 200, r.text
    pod_rank = {e["username"]: e["rank"] for e in r.json()[0]["entries"]}
    assert len(set(pod_rank.values())) > 1
    assert {d["username"]: d["rank"] for d in ov["decks"]} == pod_rank

    # The URL points at a DECK photo, not a pool or checkout photo.
    deck_files = set(
        (
            await db_session.execute(
                select(DraftPhoto.filename).where(DraftPhoto.photo_type == PhotoType.DECK)
            )
        ).scalars()
    )
    assert {d["url"].removeprefix("/uploads/") for d in ov["decks"]} == deck_files


async def test_deck_entries_show_username_only(client: AsyncClient, db_session: AsyncSession):
    _tid, cube_id = await _finished_tournament_with_photos(client, db_session)
    await db_session.execute(
        update(User)
        .where(User.username.like("Spieler %"))
        .values(first_name="Geheim", last_name="Geheimer")
    )
    await db_session.commit()

    r = await client.get(f"/cubes/{cube_id}/overview")
    assert r.status_code == 200, r.text
    ov = r.json()
    assert set(ov["decks"][0]) == {
        "rank", "username", "tournament_name", "draft_round", "pod_number", "url"
    }
    assert "Geheim" not in r.text

    zf = await _zip(client, cube_id)
    for name in zf.namelist():
        assert "Geheim" not in name
        if name.endswith(".csv"):
            assert "Geheim" not in zf.read(name).decode("utf-8-sig")


async def test_votes_and_casual(client: AsyncClient, db_session: AsyncSession):
    tid, cube_id = await _finished_tournament_with_photos(client, db_session)

    ah = await admin_headers(client)
    casual = await make_casual(client, ah, cube_id)
    join_code = (await client.get(f"/tournaments/{casual}")).json()["join_code"]
    for i in range(6):
        r = await client.post(
            "/tournaments/join",
            json={"join_code": join_code, "username": f"Casual {i}", "password": PW, **NAMES},
        )
        assert r.status_code == 200, r.text
    r = await client.post(f"/tournaments/{casual}/drafts", headers=ah)
    assert r.status_code == 201, r.text
    await db_session.execute(
        update(Tournament)
        .where(Tournament.id == uuid.UUID(casual))
        .values(status=TournamentStatus.FINISHED)
    )
    await db_session.commit()

    ov = await _overview(client, cube_id)
    assert {u["tournament_id"] for u in ov["usages"]} == {tid, casual}
    assert [v["tournament_id"] for v in ov["votes"]] == [tid]
    assert ov["totals"]["tournaments"] == 2
    assert ov["totals"]["pods"] == 2

    rows = (
        await db_session.execute(
            select(CubeVote.vote, func.count(CubeVote.id))
            .join(TournamentCube, CubeVote.tournament_cube_id == TournamentCube.id)
            .where(
                TournamentCube.tournament_id == uuid.UUID(tid),
                TournamentCube.cube_id == uuid.UUID(cube_id),
            )
            .group_by(CubeVote.vote)
        )
    ).all()
    counts = {vote: n for vote, n in rows}
    expected = {
        "desired": counts.get(VoteType.DESIRED, 0),
        "neutral": counts.get(VoteType.NEUTRAL, 0),
        "avoid": counts.get(VoteType.AVOID, 0),
    }
    assert sum(expected.values()) == 8
    vote = ov["votes"][0]
    assert {k: vote[k] for k in expected} == expected
    assert ov["vote_totals"] == expected


async def test_edge_cases(client: AsyncClient, db_session: AsyncSession, upload_dir):
    tid, cube_id = await _finished_tournament_with_photos(client, db_session)
    tid_uuid = uuid.UUID(tid)
    players = (
        await db_session.execute(
            select(TournamentPlayer, User)
            .join(User, TournamentPlayer.user_id == User.id)
            .where(TournamentPlayer.tournament_id == tid_uuid)
            .order_by(User.username)
        )
    ).all()
    slash_tp, slash_user = players[0]
    dropped_tp = players[1][0]
    missing_tp = players[2][0]

    # Username with a slash, a dropped player.
    slash_user.username = "a/b"
    dropped_tp.dropped = True
    # A tie: no match counts any more, so everyone shares place 1.
    await db_session.execute(
        update(Match)
        .where(Match.pod_id.in_(select(Pod.id).join(Draft).where(Draft.tournament_id == tid_uuid)))
        .values(reported=False)
    )
    # A second DECK photo of the "a/b" player.
    draft_id = (
        await db_session.execute(select(Draft.id).where(Draft.tournament_id == tid_uuid))
    ).scalar_one()
    extra = f"{uuid.uuid4()}.jpg"
    (upload_dir / extra).write_bytes(b"\xff\xd8second deck\xff\xd9")
    db_session.add(
        DraftPhoto(
            draft_id=draft_id,
            tournament_player_id=slash_tp.id,
            photo_type=PhotoType.DECK,
            filename=extra,
        )
    )
    await db_session.commit()
    # One deck photo file is gone from the disk.
    missing_file = (
        await db_session.execute(
            select(DraftPhoto.filename).where(
                DraftPhoto.tournament_player_id == missing_tp.id,
                DraftPhoto.photo_type == PhotoType.DECK,
            )
        )
    ).scalar_one()
    os.remove(upload_dir / missing_file)

    ov = await _overview(client, cube_id)
    assert len(ov["decks"]) == 9
    assert {d["rank"] for d in ov["decks"]} == {1}
    assert sum(d["username"] == "a/b" for d in ov["decks"]) == 2

    before = sorted((p.name, p.stat().st_mtime_ns) for p in upload_dir.iterdir())
    r = await client.get(f"/cubes/{cube_id}/overview.zip")
    assert r.status_code == 200, r.text
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = zf.namelist()
    assert {"usages.csv", "votes.csv", "decks.csv"} <= set(names)
    assert all("/" not in n.removeprefix("decks/") for n in names)
    assert len(names) == len(set(names))
    assert any(n.endswith("_2.jpg") for n in names)
    assert "decks/01_a_b_Test_Tournament_D1P1.jpg" in names
    assert "decks/01_a_b_Test_Tournament_D1P1_2.jpg" in names

    decks = _csv(zf, "decks.csv")
    assert decks[0] == ["rank", "username", "tournament", "draft", "pod", "file"]
    rows = decks[1:]
    assert len(rows) == 9
    empty = [row for row in rows if row[5] == ""]
    assert len(empty) == 1
    missing_username = (
        await db_session.execute(select(User.username).where(User.id == missing_tp.user_id))
    ).scalar_one()
    assert empty[0][1] == missing_username
    jpgs = [n for n in names if n.endswith(".jpg")]
    assert len(jpgs) == len(ov["decks"]) - 1
    assert {row[5] for row in rows if row[5]} == set(jpgs)
    slash_files = (
        await db_session.execute(
            select(DraftPhoto.filename).where(
                DraftPhoto.tournament_player_id == slash_tp.id,
                DraftPhoto.photo_type == PhotoType.DECK,
            )
        )
    ).scalars().all()
    assert sorted(
        zf.read(f"decks/01_a_b_Test_Tournament_D1P1{s}.jpg") for s in ("", "_2")
    ) == sorted((upload_dir / f).read_bytes() for f in slash_files)
    assert zf.getinfo(jpgs[0]).compress_type == zipfile.ZIP_STORED
    assert zf.getinfo("decks.csv").compress_type == zipfile.ZIP_DEFLATED

    assert sorted((p.name, p.stat().st_mtime_ns) for p in upload_dir.iterdir()) == before


async def test_zip_ignores_paths_outside_upload_dir(
    client: AsyncClient, db_session: AsyncSession, tmp_path, monkeypatch
):
    inside = tmp_path / "uploads"
    monkeypatch.setattr(settings, "upload_dir", str(inside))
    tid, cube_id = await _finished_tournament_with_photos(client, db_session)
    (tmp_path / "outside.jpg").write_bytes(b"outside secret")
    os.symlink(tmp_path / "outside.jpg", inside / "link.jpg")

    deck_ids = (
        await db_session.execute(
            select(DraftPhoto.id).where(DraftPhoto.photo_type == PhotoType.DECK).limit(2)
        )
    ).scalars().all()
    await db_session.execute(
        update(DraftPhoto).where(DraftPhoto.id == deck_ids[0]).values(filename="../outside.jpg")
    )
    await db_session.execute(
        update(DraftPhoto).where(DraftPhoto.id == deck_ids[1]).values(filename="link.jpg")
    )
    await db_session.commit()

    zf = await _zip(client, cube_id)
    for name in zf.namelist():
        assert zf.read(name) != b"outside secret"
    rows = _csv(zf, "decks.csv")[1:]
    assert len(rows) == 8
    assert sum(row[5] == "" for row in rows) == 2
    assert len([n for n in zf.namelist() if n.endswith(".jpg")]) == 6


async def test_zip_filename_unicode(client: AsyncClient, db_session: AsyncSession):
    _tid, cube_id = await _finished_tournament_with_photos(client, db_session)
    await db_session.execute(
        update(Cube).where(Cube.id == uuid.UUID(cube_id)).values(name="Ω Cube")
    )
    await db_session.commit()

    r = await client.get(f"/cubes/{cube_id}/overview.zip")
    assert r.status_code == 200, r.text
    disposition = r.headers["content-disposition"]
    assert disposition.startswith("attachment; ")
    assert 'filename="_ Cube.zip"' in disposition
    assert "filename*=UTF-8''%CE%A9%20Cube.zip" in disposition


async def test_zip_csv_header(client: AsyncClient, db_session: AsyncSession):
    tid, cube_id = await _finished_tournament_with_photos(client, db_session)
    await _rename(db_session, tid, "Ärger; Turnier")
    zf = await _zip(client, cube_id)

    decks_csv = zf.read("decks.csv").decode("utf-8-sig")
    assert decks_csv.splitlines()[0] == "rank;username;tournament;draft;pod;file"

    usages = _csv(zf, "usages.csv")
    assert usages[0] == ["tournament", "date", "draft", "pod", "players"]
    draft_date = (
        await db_session.execute(
            select(Draft.created_at).where(Draft.tournament_id == uuid.UUID(tid))
        )
    ).scalar_one()
    assert usages[1] == ["Ärger; Turnier", draft_date.date().isoformat(), "1", "1", "8"]

    votes = _csv(zf, "votes.csv")
    assert votes[0] == ["tournament", "desired", "neutral", "avoid"]
    assert votes[1][0] == "Ärger; Turnier"
    assert sum(int(n) for n in votes[1][1:]) == 8

    decks = _csv(zf, "decks.csv")
    assert all(row[2] == "Ärger; Turnier" for row in decks[1:])
    assert all(row[5].startswith("decks/") and "_Turnier_D1P1" in row[5] for row in decks[1:])


async def test_cube_without_usage(client: AsyncClient, db_session: AsyncSession):
    ah = await admin_headers(client)
    r = await client.post("/cubes", json={"name": "Unbenutzt"}, headers=ah)
    assert r.status_code == 201, r.text
    cube_id = r.json()["id"]

    ov = await _overview(client, cube_id)
    assert ov["cube"]["name"] == "Unbenutzt"
    assert ov["cube"]["owner"] is None
    assert (ov["usages"], ov["votes"], ov["decks"]) == ([], [], [])
    assert ov["vote_totals"] == {"desired": 0, "neutral": 0, "avoid": 0}
    assert ov["totals"] == {"tournaments": 0, "pods": 0, "players": 0}

    zf = await _zip(client, cube_id)
    assert sorted(zf.namelist()) == ["decks.csv", "usages.csv", "votes.csv"]
    assert _csv(zf, "usages.csv") == [["tournament", "date", "draft", "pod", "players"]]
    assert _csv(zf, "votes.csv") == [["tournament", "desired", "neutral", "avoid"]]
    assert _csv(zf, "decks.csv") == [["rank", "username", "tournament", "draft", "pod", "file"]]


async def _count_queries(client: AsyncClient, cube_id: str) -> int:
    statements: list[str] = []

    def _record(conn, cursor, statement, *args):
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", _record)
    try:
        await _overview(client, cube_id)
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _record)
    return len(statements)


async def test_fixed_number_of_queries(client: AsyncClient, db_session: AsyncSession):
    tid_a, cube_id = await _finished_tournament_with_photos(client, db_session)
    one = await _count_queries(client, cube_id)
    tid_b, _ = await _finished_tournament_with_photos(client, db_session)
    assert await _count_queries(client, cube_id) == one

    ov = await _overview(client, cube_id)
    assert {u["tournament_id"] for u in ov["usages"]} == {tid_a, tid_b}
    # The same eight accounts played both times.
    assert ov["totals"] == {"tournaments": 2, "pods": 2, "players": 8}
    assert len(ov["decks"]) == 16


async def test_csv_cells_cannot_start_formulas(client: AsyncClient, db_session: AsyncSession):
    tid, cube_id = await _finished_tournament_with_photos(client, db_session)
    await db_session.execute(
        update(User).where(User.username == "Spieler 1").values(username='=HYPERLINK("x")')
    )
    await db_session.commit()
    await _rename(db_session, tid, "@Turnier")

    ov = await _overview(client, cube_id)
    assert '=HYPERLINK("x")' in {d["username"] for d in ov["decks"]}

    zf = await _zip(client, cube_id)
    decks = _csv(zf, "decks.csv")[1:]
    assert "'=HYPERLINK(\"x\")" in {row[1] for row in decks}
    assert not any(row[1].startswith("=") for row in decks)
    assert {row[2] for row in decks} == {"'@Turnier"}
    assert _csv(zf, "usages.csv")[1][0] == "'@Turnier"
    assert _csv(zf, "votes.csv")[1][0] == "'@Turnier"
    # Numbers stay numbers.
    assert all(row[0].isdigit() for row in decks)


async def test_zip_headers_survive_odd_cube_names(client: AsyncClient, db_session: AsyncSession):
    _tid, cube_id = await _finished_tournament_with_photos(client, db_session)
    name = 'a"b\\c\r\nd/e;f'
    await db_session.execute(update(Cube).where(Cube.id == uuid.UUID(cube_id)).values(name=name))
    await db_session.commit()

    r = await client.get(f"/cubes/{cube_id}/overview.zip")
    assert r.status_code == 200, r.text
    disposition = r.headers["content-disposition"]
    assert "\r" not in disposition and "\n" not in disposition
    assert disposition == (
        'attachment; filename="a_b_c__d_e;f.zip"; '
        "filename*=UTF-8''a%22b%5Cc%0D%0Ad%2Fe%3Bf.zip"
    )
    assert r.headers["content-length"] == str(len(r.content))
    assert zipfile.ZipFile(io.BytesIO(r.content)).testzip() is None


async def test_deck_photo_from_another_draft_is_not_shown(
    client: AsyncClient, db_session: AsyncSession, upload_dir
):
    tid, cube_id = await _finished_tournament_with_photos(client, db_session)
    tid_uuid = uuid.UUID(tid)
    tp_id = (
        await db_session.execute(
            select(TournamentPlayer.id).where(TournamentPlayer.tournament_id == tid_uuid).limit(1)
        )
    ).scalar_one()
    other = Draft(tournament_id=tid_uuid, round_number=2)
    db_session.add(other)
    await db_session.flush()
    filename = f"{uuid.uuid4()}.jpg"
    (upload_dir / filename).write_bytes(b"other draft deck")
    db_session.add(
        DraftPhoto(
            draft_id=other.id, tournament_player_id=tp_id,
            photo_type=PhotoType.DECK, filename=filename,
        )
    )
    await db_session.commit()

    ov = await _overview(client, cube_id)
    assert len(ov["decks"]) == 8
    assert f"/uploads/{filename}" not in {d["url"] for d in ov["decks"]}
    zf = await _zip(client, cube_id)
    assert all(zf.read(n) != b"other draft deck" for n in zf.namelist())
