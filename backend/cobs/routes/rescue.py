import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.dependencies import require_admin
from cobs.database import get_db
from cobs.logic.points import count_reported, reaggregate_players
from cobs.logic.ws_manager import manager
from cobs.models.draft import Draft, Pod
from cobs.models.match import Match
from cobs.models.tournament import Tournament, TournamentStatus
from cobs.models.user import User
from cobs.schemas.rescue import ConfirmRequest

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
    admin: User = Depends(require_admin),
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
