import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.dependencies import require_tournament_manager
from cobs.database import get_db
from cobs.logic.points import count_reported, reaggregate_players
from cobs.logic.ws_manager import manager
from cobs.models.cube import TournamentCube
from cobs.models.draft import Draft, DraftStatus, Pod, PodPlayer
from cobs.models.match import Match
from cobs.models.photo import DraftPhoto
from cobs.models.tournament import Tournament, TournamentStatus
from cobs.models.user import User
from cobs.routes.drafts import _draft_load_options, _draft_to_response
from cobs.schemas.draft import DraftResponse
from cobs.schemas.rescue import ConfirmRequest, PodCubeChange

router = APIRouter(
    prefix="/tournaments/{tournament_id}/drafts/{draft_id}",
    tags=["rescue"],
)


async def _load_pod(
    tournament_id: uuid.UUID, draft_id: uuid.UUID, pod_id: uuid.UUID, db: AsyncSession
) -> tuple[Tournament, Draft, Pod]:
    """Pod, its draft and tournament; 404 unless all three match the URL."""
    result = await db.execute(
        select(Pod, Draft, Tournament)
        .join(Draft, Pod.draft_id == Draft.id)
        .join(Tournament, Draft.tournament_id == Tournament.id)
        .where(
            Pod.id == pod_id,
            Draft.id == draft_id,
            Tournament.id == tournament_id,
        )
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Pod not found")
    pod, draft, tournament = row
    return tournament, draft, pod


async def _has_later_draft(draft: Draft, db: AsyncSession) -> bool:
    result = await db.execute(
        select(Draft.id).where(
            Draft.tournament_id == draft.tournament_id,
            Draft.round_number > draft.round_number,
        )
    )
    return result.first() is not None


@router.post("/pods/{pod_id}/reset-round")
async def reset_round(
    tournament_id: uuid.UUID,
    draft_id: uuid.UUID,
    pod_id: uuid.UUID,
    body: ConfirmRequest,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    """Delete the last swiss round of a pod and recompute the stored points."""
    tournament, draft, pod = await _load_pod(tournament_id, draft_id, pod_id, db)

    if tournament.status == TournamentStatus.FINISHED:
        raise HTTPException(status_code=400, detail="Turnier ist beendet")
    if await _has_later_draft(draft, db):
        raise HTTPException(status_code=409, detail="Es gibt schon einen späteren Draft")

    matches_result = await db.execute(select(Match).where(Match.pod_id == pod_id))
    pod_matches = matches_result.scalars().all()
    if not pod_matches:
        raise HTTPException(status_code=400, detail="Pod hat noch keine Runde")

    swiss_round = max(m.swiss_round for m in pod_matches)
    last_round = [m for m in pod_matches if m.swiss_round == swiss_round]
    reported = count_reported(last_round)
    if reported > 0 and not body.force:
        raise HTTPException(
            status_code=409,
            detail=f"Runde {swiss_round} hat schon {reported} gemeldete Ergebnisse. "
            "Zurücksetzen bitte bestätigen.",
        )

    # Read everything needed later before the delete/commit expires it
    player_ids = [
        pid for m in last_round for pid in (m.player1_id, m.player2_id) if pid is not None
    ]
    deleted_matches = len(last_round)
    draft_id_str = str(draft.id)
    pod_id_str = str(pod.id)

    await db.execute(
        delete(Match).where(Match.pod_id == pod_id, Match.swiss_round == swiss_round)
    )
    # The session still holds the deleted matches; drop them so the
    # re-aggregation below only sees what is left in the database.
    db.expire_all()
    pod.timer_ends_at = None
    pod.timer_paused_remaining = None
    await reaggregate_players(player_ids, db)
    await db.commit()

    await manager.broadcast(
        str(tournament_id),
        "round_reset",
        {"draft_id": draft_id_str, "pod_id": pod_id_str, "swiss_round": swiss_round},
    )

    return {
        "pod_id": pod_id_str,
        "swiss_round": swiss_round,
        "deleted_matches": deleted_matches,
    }


@router.post("/reset")
async def reset_draft(
    tournament_id: uuid.UUID,
    draft_id: uuid.UUID,
    body: ConfirmRequest,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    """Delete the latest draft with its pods and matches; refuse if it has photos."""
    result = await db.execute(
        select(Draft, Tournament)
        .join(Tournament, Draft.tournament_id == Tournament.id)
        .where(Draft.id == draft_id, Tournament.id == tournament_id)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    draft, tournament = row

    if tournament.status == TournamentStatus.FINISHED:
        raise HTTPException(status_code=400, detail="Turnier ist beendet")
    if await _has_later_draft(draft, db):
        raise HTTPException(
            status_code=409, detail="Nur der letzte Draft kann zurückgesetzt werden"
        )

    photos = (
        await db.execute(
            select(func.count()).select_from(DraftPhoto).where(DraftPhoto.draft_id == draft_id)
        )
    ).scalar_one()
    if photos > 0:
        raise HTTPException(
            status_code=409,
            detail=f"Draft hat {photos} Fotos und kann nicht zurückgesetzt werden",
        )

    pod_ids = select(Pod.id).where(Pod.draft_id == draft_id)
    matches_result = await db.execute(select(Match).where(Match.pod_id.in_(pod_ids)))
    reported = count_reported(matches_result.scalars().all())
    if reported > 0 and not body.force:
        raise HTTPException(
            status_code=409,
            detail=f"Draft hat schon {reported} gemeldete Ergebnisse. "
            "Zurücksetzen bitte bestätigen.",
        )

    # Read everything needed later before the delete expires it
    pp_result = await db.execute(
        select(PodPlayer.tournament_player_id).where(PodPlayer.pod_id.in_(pod_ids))
    )
    player_ids = list(pp_result.scalars().all())
    round_number = draft.round_number
    draft_id_str = str(draft.id)

    await db.execute(delete(Match).where(Match.pod_id.in_(pod_ids)))
    await db.execute(delete(PodPlayer).where(PodPlayer.pod_id.in_(pod_ids)))
    await db.execute(delete(Pod).where(Pod.draft_id == draft_id))
    await db.execute(delete(Draft).where(Draft.id == draft_id))
    # The session still holds the deleted rows; drop them so the
    # re-aggregation below only sees what is left in the database.
    db.expire_all()
    await reaggregate_players(player_ids, db)

    previous = (
        await db.execute(
            select(Draft).where(
                Draft.tournament_id == tournament_id,
                Draft.round_number == round_number - 1,
            )
        )
    ).scalar_one_or_none()
    new_status: str | None = None
    if previous is not None:
        previous.status = DraftStatus.ACTIVE
        await db.execute(
            update(Pod)
            .where(Pod.draft_id == previous.id)
            .values(timer_ends_at=None, timer_paused_remaining=None)
        )
    else:
        tournament = (
            await db.execute(select(Tournament).where(Tournament.id == tournament_id))
        ).scalar_one()
        # Casual tournaments have no voting phase: back to registration.
        target = TournamentStatus.SETUP if tournament.is_casual else TournamentStatus.VOTING
        if tournament.status != target:
            new_status = target.value
        tournament.status = target
    await db.commit()

    await manager.broadcast(str(tournament_id), "draft_reset", {"draft_id": draft_id_str})
    if new_status is not None:
        await manager.broadcast(str(tournament_id), "status_changed", {"status": new_status})

    return {"draft_id": draft_id_str, "round_number": round_number}


@router.patch("/pods/{pod_id}", response_model=DraftResponse)
async def swap_pod_cube(
    tournament_id: uuid.UUID,
    draft_id: uuid.UUID,
    pod_id: uuid.UUID,
    body: PodCubeChange,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    """Give a pod another cube of the tournament; swap with the pod that had it."""
    tournament, draft, pod = await _load_pod(tournament_id, draft_id, pod_id, db)

    new_tc = (
        await db.execute(
            select(TournamentCube).where(
                TournamentCube.tournament_id == tournament_id,
                TournamentCube.cube_id == body.cube_id,
            )
        )
    ).scalar_one_or_none()
    if new_tc is None:
        raise HTTPException(status_code=400, detail="Cube gehört nicht zu diesem Turnier")

    if new_tc.id != pod.tournament_cube_id:
        other = (
            await db.execute(
                select(Pod).where(
                    Pod.draft_id == draft_id,
                    Pod.id != pod_id,
                    Pod.tournament_cube_id == new_tc.id,
                )
            )
        ).scalars().all()
        for other_pod in other:
            other_pod.tournament_cube_id = pod.tournament_cube_id
        pod.tournament_cube_id = new_tc.id
        await db.commit()

        await manager.broadcast(
            str(tournament_id),
            "pod_changed",
            {"draft_id": str(draft_id), "pod_id": str(pod_id)},
        )

    # Fresh load: the commit expired the pods and their cube relationships
    db.expire_all()
    result = await db.execute(
        select(Draft).where(Draft.id == draft_id).options(*_draft_load_options())
    )
    return _draft_to_response(result.scalar_one())
