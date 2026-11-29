"""Public cube page: every finished, real tournament that drafted a cube."""

import csv
import io
import os
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from cobs.logic.filenames import _safe_filename
from cobs.logic.standings import rank_pod
from cobs.logic.swiss import MatchResult
from cobs.models.cube import Cube, TournamentCube
from cobs.models.draft import Draft, Pod, PodPlayer
from cobs.models.match import Match
from cobs.models.photo import DraftPhoto, PhotoType
from cobs.models.tournament import Tournament, TournamentPlayer, TournamentStatus
from cobs.models.vote import CubeVote, VoteType
from cobs.schemas.cube_overview import (
    CubeDeck,
    CubeOverview,
    CubeOverviewCube,
    CubeTotals,
    CubeUsage,
    CubeVotes,
    VoteTotals,
)

# Running tournaments would let players spy on decks; test tournaments are made up.
_SHOWN = (Tournament.status == TournamentStatus.FINISHED, Tournament.is_test.is_(False))


@dataclass
class DeckItem:
    """A deck as answered, plus what only the ZIP needs."""

    deck: CubeDeck
    filename: str
    date: datetime


@dataclass
class CubeOverviewData:
    cube: CubeOverviewCube
    usages: list[CubeUsage]
    votes: list[CubeVotes]
    vote_totals: VoteTotals
    decks: list[DeckItem]
    totals: CubeTotals

    def response(self) -> CubeOverview:
        return CubeOverview(
            cube=self.cube,
            usages=self.usages,
            votes=self.votes,
            vote_totals=self.vote_totals,
            decks=[item.deck for item in self.decks],
            totals=self.totals,
        )


def _results(matches: list[Match]) -> list[MatchResult]:
    return [
        MatchResult(
            player1_id=str(m.player1_id),
            player2_id=str(m.player2_id) if m.player2_id else None,
            player1_wins=m.player1_wins,
            player2_wins=m.player2_wins,
            is_bye=m.is_bye,
        )
        for m in matches
    ]


async def _votes(db: AsyncSession, cube_id: uuid.UUID) -> list[CubeVotes]:
    """Vote counts per tournament; casual tournaments have no voting and are left out."""
    rows = (
        await db.execute(
            select(
                Tournament.id,
                Tournament.name,
                Tournament.created_at,
                CubeVote.vote,
                func.count(CubeVote.id),
            )
            .select_from(TournamentCube)
            .join(Tournament, TournamentCube.tournament_id == Tournament.id)
            .outerjoin(CubeVote, CubeVote.tournament_cube_id == TournamentCube.id)
            .where(TournamentCube.cube_id == cube_id, Tournament.is_casual.is_(False), *_SHOWN)
            .group_by(Tournament.id, Tournament.name, Tournament.created_at, CubeVote.vote)
        )
    ).all()
    by_tournament: dict[uuid.UUID, tuple[datetime, CubeVotes]] = {}
    for tid, name, created_at, vote, count in rows:
        _, entry = by_tournament.setdefault(
            tid,
            (created_at, CubeVotes(
                tournament_id=tid, tournament_name=name, desired=0, neutral=0, avoid=0
            )),
        )
        if vote is not None:
            setattr(entry, VoteType(vote).value.lower(), count)
    ordered = sorted(
        by_tournament.values(), key=lambda pair: (pair[1].tournament_name, str(pair[1].tournament_id))
    )
    ordered.sort(key=lambda pair: pair[0], reverse=True)
    return [entry for _, entry in ordered]


async def build_cube_overview(db: AsyncSession, cube_id: uuid.UUID) -> CubeOverviewData | None:
    """Usages, votes and DECK photos of one cube; None if the cube does not exist."""
    cube = (
        await db.execute(select(Cube).options(selectinload(Cube.owner)).where(Cube.id == cube_id))
    ).scalar_one_or_none()
    if cube is None:
        return None

    pod_rows = (
        await db.execute(
            select(Pod, Draft, Tournament)
            .join(Draft, Pod.draft_id == Draft.id)
            .join(Tournament, Draft.tournament_id == Tournament.id)
            .join(TournamentCube, Pod.tournament_cube_id == TournamentCube.id)
            .where(TournamentCube.cube_id == cube_id, *_SHOWN)
            .options(
                selectinload(Pod.players)
                .selectinload(PodPlayer.tournament_player)
                .selectinload(TournamentPlayer.user)
            )
        )
    ).all()
    pod_ids = [pod.id for pod, _, _ in pod_rows]

    matches_by_pod: dict[uuid.UUID, list[Match]] = {pid: [] for pid in pod_ids}
    photos: list[tuple[DraftPhoto, uuid.UUID]] = []
    if pod_ids:
        for m in (
            await db.execute(
                select(Match).where(Match.pod_id.in_(pod_ids), Match.reported.is_(True))
            )
        ).scalars():
            matches_by_pod[m.pod_id].append(m)
        # Only photos from the draft of the pod the player sat in.
        photos = [
            (photo, pod_id)
            for photo, pod_id in (
                await db.execute(
                    select(DraftPhoto, Pod.id)
                    .join(
                        PodPlayer,
                        PodPlayer.tournament_player_id == DraftPhoto.tournament_player_id,
                    )
                    .join(Pod, (Pod.id == PodPlayer.pod_id) & (Pod.draft_id == DraftPhoto.draft_id))
                    .where(Pod.id.in_(pod_ids), DraftPhoto.photo_type == PhotoType.DECK)
                )
            ).all()
        ]

    votes = await _votes(db, cube_id)

    usages: list[tuple[str, CubeUsage]] = []
    ranks: dict[uuid.UUID, dict[str, int]] = {}
    pods: dict[uuid.UUID, tuple[Pod, Draft, Tournament]] = {}
    usernames: dict[uuid.UUID, str] = {}
    people: set[uuid.UUID] = set()
    for pod, draft, tournament in pod_rows:
        pods[pod.id] = (pod, draft, tournament)
        player_ids = [
            str(pp.tournament_player_id) for pp in sorted(pod.players, key=lambda p: p.seat_number)
        ]
        ranks[pod.id] = rank_pod(player_ids, _results(matches_by_pod[pod.id]))
        for pp in pod.players:
            usernames[pp.tournament_player_id] = pp.tournament_player.user.username
            people.add(pp.tournament_player.user_id)
        usages.append((str(draft.id), CubeUsage(
            tournament_id=tournament.id,
            tournament_name=tournament.name,
            date=draft.created_at,
            draft_round=draft.round_number,
            pod_number=pod.pod_number,
            player_count=len(pod.players),
        )))
    usages.sort(key=lambda pair: (pair[1].pod_number, pair[0]))
    usages.sort(key=lambda pair: pair[1].date, reverse=True)

    decks: list[tuple[tuple, DeckItem]] = []
    for photo, pod_id in photos:
        pod, draft, tournament = pods[pod_id]
        username = usernames[photo.tournament_player_id]
        deck = CubeDeck(
            rank=ranks[pod_id][str(photo.tournament_player_id)],
            username=username,
            tournament_name=tournament.name,
            draft_round=draft.round_number,
            pod_number=pod.pod_number,
            url=f"/uploads/{os.path.basename(photo.filename)}",
        )
        tail = (pod.pod_number, username, photo.created_at, str(photo.id))
        decks.append(((deck.rank, draft.created_at, tail), DeckItem(
            deck=deck, filename=photo.filename, date=draft.created_at
        )))
    # rank ascending, then date descending, then pod, username, photo time.
    decks.sort(key=lambda pair: pair[0][2])
    decks.sort(key=lambda pair: pair[0][1], reverse=True)
    decks.sort(key=lambda pair: pair[0][0])

    return CubeOverviewData(
        cube=CubeOverviewCube.model_validate(cube),
        usages=[usage for _, usage in usages],
        votes=votes,
        vote_totals=VoteTotals(
            desired=sum(v.desired for v in votes),
            neutral=sum(v.neutral for v in votes),
            avoid=sum(v.avoid for v in votes),
        ),
        decks=[item for _, item in decks],
        totals=CubeTotals(
            tournaments=len({usage.tournament_id for _, usage in usages}),
            pods=len(usages),
            players=len(people),
        ),
    )


def _csv_bytes(header: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(header)
    writer.writerows(rows)
    # BOM so Excel opens it as UTF-8 right away.
    return buf.getvalue().encode("utf-8-sig")


def _photo_path(upload_dir: str, filename: str) -> str | None:
    """The photo's file inside upload_dir, or None if it is missing or lies outside."""
    root = os.path.realpath(upload_dir)
    path = os.path.realpath(os.path.join(upload_dir, os.path.basename(filename)))
    if path == root or os.path.commonpath([root, path]) != root or not os.path.isfile(path):
        return None
    return path


def write_overview_zip(data: CubeOverviewData, upload_dir: str, out: BinaryIO) -> None:
    """Deck photos (read only) plus usages.csv, votes.csv and decks.csv."""
    deck_rows: list[list] = []
    counts: dict[str, int] = {}
    with zipfile.ZipFile(out, "w") as zf:
        for item in data.decks:
            d = item.deck
            base = (
                f"decks/{d.rank:02d}_{_safe_filename(d.username)}_"
                f"{_safe_filename(d.tournament_name)}_D{d.draft_round}P{d.pod_number}"
            )
            # Counting per name also separates two players whose safe names collide.
            n = counts.get(base, 0) + 1
            counts[base] = n
            arcname = f"{base}{'' if n == 1 else f'_{n}'}.jpg"
            path = _photo_path(upload_dir, item.filename)
            if path is None:
                arcname = ""
            else:
                # JPEG is compressed already.
                zf.write(path, arcname, compress_type=zipfile.ZIP_STORED)
            deck_rows.append(
                [d.rank, d.username, d.tournament_name, d.draft_round, d.pod_number, arcname]
            )

        csvs = {
            "usages.csv": _csv_bytes(
                ["tournament", "date", "draft", "pod", "players"],
                [
                    [u.tournament_name, u.date.date().isoformat(), u.draft_round,
                     u.pod_number, u.player_count]
                    for u in data.usages
                ],
            ),
            "votes.csv": _csv_bytes(
                ["tournament", "desired", "neutral", "avoid"],
                [[v.tournament_name, v.desired, v.neutral, v.avoid] for v in data.votes],
            ),
            "decks.csv": _csv_bytes(
                ["rank", "username", "tournament", "draft", "pod", "file"], deck_rows
            ),
        }
        for name, content in csvs.items():
            zf.writestr(name, content, compress_type=zipfile.ZIP_DEFLATED)
