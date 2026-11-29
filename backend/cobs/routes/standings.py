import uuid
from collections.abc import Iterable

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from cobs.auth.dependencies import require_tournament_manager
from cobs.database import get_db
from cobs.logic.pdf import generate_standings_pdf
from cobs.logic.standings import StandingsEntry, calculate_standings, rank_pod
from cobs.logic.swiss import MatchResult
from cobs.models.cube import TournamentCube
from cobs.models.draft import Draft, Pod, PodPlayer
from cobs.models.match import Match
from cobs.models.tournament import Tournament, TournamentPlayer
from cobs.models.user import User
from cobs.schemas.standings import (
    PodStandingsEntryResponse,
    PodStandingsResponse,
    StandingsEntryResponse,
)

router = APIRouter(prefix="/tournaments/{tournament_id}/standings", tags=["standings"])
pod_router = APIRouter(
    prefix="/tournaments/{tournament_id}/drafts/{draft_id}/standings", tags=["standings"]
)


def _to_results(matches: Iterable[Match]) -> list[MatchResult]:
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


def _entry_response(e: StandingsEntry, username: str) -> StandingsEntryResponse:
    return StandingsEntryResponse(
        player_id=uuid.UUID(e.player_id),
        username=username,
        match_points=e.match_points,
        match_wins=e.match_wins,
        match_losses=e.match_losses,
        match_draws=e.match_draws,
        game_wins=e.game_wins,
        game_losses=e.game_losses,
        omw_percent=e.omw_percent,
        gw_percent=e.gw_percent,
        ogw_percent=e.ogw_percent,
        dropped=e.dropped,
    )


@router.get("", response_model=list[StandingsEntryResponse])
async def get_standings(
    tournament_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    # Verify tournament exists
    t_result = await db.execute(
        select(Tournament).where(Tournament.id == tournament_id)
    )
    if not t_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Tournament not found")

    # Get all players
    tp_result = await db.execute(
        select(TournamentPlayer)
        .where(TournamentPlayer.tournament_id == tournament_id)
        .options(selectinload(TournamentPlayer.user))
    )
    tournament_players = tp_result.scalars().all()
    tp_map = {str(tp.id): tp for tp in tournament_players}

    # Get all reported matches
    match_result = await db.execute(
        select(Match)
        .join(Pod)
        .join(Draft)
        .where(Draft.tournament_id == tournament_id, Match.reported.is_(True))
    )
    matches = match_result.scalars().all()

    results = _to_results(matches)

    dropped_ids = {str(tp.id) for tp in tournament_players if tp.dropped}
    player_ids = [str(tp.id) for tp in tournament_players]

    entries = calculate_standings(player_ids, results, dropped_ids)

    return [_entry_response(e, tp_map[e.player_id].user.username) for e in entries]


@router.get("/pdf")
async def get_standings_pdf(
    tournament_id: uuid.UUID,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    # Load tournament
    t_result = await db.execute(
        select(Tournament).where(Tournament.id == tournament_id)
    )
    tournament = t_result.scalar_one_or_none()
    if not tournament:
        raise HTTPException(status_code=404, detail="Tournament not found")

    # Get latest draft for round label
    draft_result = await db.execute(
        select(Draft)
        .where(Draft.tournament_id == tournament_id)
        .order_by(Draft.round_number.desc())
    )
    latest_draft = draft_result.scalars().first()
    round_label = f"Runde {latest_draft.round_number}" if latest_draft else "Runde 0"

    # Get all players
    tp_result = await db.execute(
        select(TournamentPlayer)
        .where(TournamentPlayer.tournament_id == tournament_id)
        .options(selectinload(TournamentPlayer.user))
    )
    tournament_players = tp_result.scalars().all()
    tp_map = {str(tp.id): tp for tp in tournament_players}

    # Get all reported matches
    match_result = await db.execute(
        select(Match)
        .join(Pod)
        .join(Draft)
        .where(Draft.tournament_id == tournament_id, Match.reported.is_(True))
    )
    matches = match_result.scalars().all()

    results = _to_results(matches)

    dropped_ids = {str(tp.id) for tp in tournament_players if tp.dropped}
    player_ids = [str(tp.id) for tp in tournament_players]

    entries = calculate_standings(player_ids, results, dropped_ids)

    standings = [
        {
            "rank": i + 1,
            "username": tp_map[e.player_id].user.username,
            "match_points": e.match_points,
            "record": f"{e.match_wins}-{e.match_losses}-{e.match_draws}",
            "omw": f"{e.omw_percent * 100:.2f}%",
            "gw": f"{e.gw_percent * 100:.2f}%",
            "ogw": f"{e.ogw_percent * 100:.2f}%",
            "dropped": e.dropped,
        }
        for i, e in enumerate(entries)
    ]

    pdf_bytes = generate_standings_pdf(tournament.name, round_label, standings)
    return Response(content=pdf_bytes, media_type="application/pdf")


@pod_router.get("", response_model=list[PodStandingsResponse])
async def get_pod_standings(
    tournament_id: uuid.UUID,
    draft_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Standings of each pod of one draft, from that pod's reported matches only."""
    draft_result = await db.execute(
        select(Draft)
        .where(Draft.id == draft_id, Draft.tournament_id == tournament_id)
        .options(
            selectinload(Draft.pods)
            .selectinload(Pod.players)
            .selectinload(PodPlayer.tournament_player)
            .selectinload(TournamentPlayer.user),
            selectinload(Draft.pods)
            .selectinload(Pod.tournament_cube)
            .selectinload(TournamentCube.cube),
        )
    )
    draft = draft_result.scalar_one_or_none()
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")

    pod_ids = [pod.id for pod in draft.pods]
    matches_by_pod: dict[uuid.UUID, list[Match]] = {pid: [] for pid in pod_ids}
    if pod_ids:
        match_result = await db.execute(
            select(Match).where(Match.pod_id.in_(pod_ids), Match.reported.is_(True))
        )
        for m in match_result.scalars().all():
            matches_by_pod[m.pod_id].append(m)

    response = []
    for pod in sorted(draft.pods, key=lambda p: p.pod_number):
        pod_players = sorted(pod.players, key=lambda pp: pp.seat_number)
        tp_map = {str(pp.tournament_player_id): pp.tournament_player for pp in pod_players}
        player_ids = [str(pp.tournament_player_id) for pp in pod_players]

        results = _to_results(matches_by_pod[pod.id])
        entries = calculate_standings(player_ids, results)
        ranks = rank_pod(player_ids, results)

        response.append(PodStandingsResponse(
            pod_id=pod.id,
            pod_number=pod.pod_number,
            cube_name=pod.tournament_cube.cube.name,
            entries=[
                PodStandingsEntryResponse(
                    **_entry_response(e, tp_map[e.player_id].user.username).model_dump()
                    | {"dropped": tp_map[e.player_id].dropped},
                    rank=ranks[e.player_id],
                )
                for e in entries
            ],
        ))
    return response
