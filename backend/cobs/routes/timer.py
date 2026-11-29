import math
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.dependencies import require_tournament_manager
from cobs.database import get_db
from cobs.logic.ws_manager import manager
from cobs.models.draft import Draft, Pod
from cobs.models.user import User
from cobs.schemas.timer import TimerAdjustRequest, TimerSetRequest

router = APIRouter(tags=["timer"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _timer_payload(pod: Pod) -> dict:
    return {
        "pod_id": str(pod.id),
        "timer_ends_at": _as_utc(pod.timer_ends_at).isoformat() if pod.timer_ends_at else None,
        "timer_paused_remaining": pod.timer_paused_remaining,
    }


async def _load_pod_in_tournament(
    tournament_id: uuid.UUID, pod_id: uuid.UUID, db: AsyncSession
) -> Pod:
    result = await db.execute(
        select(Pod)
        .join(Draft, Pod.draft_id == Draft.id)
        .where(Pod.id == pod_id, Draft.tournament_id == tournament_id)
    )
    pod = result.scalar_one_or_none()
    if not pod:
        raise HTTPException(status_code=404, detail="Pod not found")
    return pod


async def _commit_and_broadcast(
    tournament_id: uuid.UUID, pod: Pod, db: AsyncSession
) -> dict:
    # Build the payload before commit (SQLAlchemy expires attributes after commit)
    payload = _timer_payload(pod)
    await db.commit()
    await manager.broadcast(str(tournament_id), "timer_update", payload)
    return payload


@router.post("/tournaments/{tournament_id}/pods/{pod_id}/timer")
async def set_timer(
    tournament_id: uuid.UUID,
    pod_id: uuid.UUID,
    body: TimerSetRequest,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    pod = await _load_pod_in_tournament(tournament_id, pod_id, db)

    if body.minutes and body.minutes > 0:
        pod.timer_ends_at = _now() + timedelta(minutes=body.minutes)
    else:
        pod.timer_ends_at = None
    pod.timer_paused_remaining = None

    return await _commit_and_broadcast(tournament_id, pod, db)


@router.post("/tournaments/{tournament_id}/pods/{pod_id}/timer/pause")
async def pause_timer(
    tournament_id: uuid.UUID,
    pod_id: uuid.UUID,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    pod = await _load_pod_in_tournament(tournament_id, pod_id, db)
    if pod.timer_paused_remaining is not None:
        raise HTTPException(status_code=400, detail="Timer ist schon pausiert")
    if pod.timer_ends_at is None:
        raise HTTPException(status_code=400, detail="Kein Timer gesetzt")

    pod.timer_paused_remaining = math.floor(
        (_as_utc(pod.timer_ends_at) - _now()).total_seconds()
    )
    pod.timer_ends_at = None

    return await _commit_and_broadcast(tournament_id, pod, db)


@router.post("/tournaments/{tournament_id}/pods/{pod_id}/timer/resume")
async def resume_timer(
    tournament_id: uuid.UUID,
    pod_id: uuid.UUID,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    pod = await _load_pod_in_tournament(tournament_id, pod_id, db)
    if pod.timer_paused_remaining is None:
        raise HTTPException(status_code=400, detail="Timer ist nicht pausiert")

    pod.timer_ends_at = _now() + timedelta(seconds=pod.timer_paused_remaining)
    pod.timer_paused_remaining = None

    return await _commit_and_broadcast(tournament_id, pod, db)


@router.post("/tournaments/{tournament_id}/pods/{pod_id}/timer/adjust")
async def adjust_timer(
    tournament_id: uuid.UUID,
    pod_id: uuid.UUID,
    body: TimerAdjustRequest,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    pod = await _load_pod_in_tournament(tournament_id, pod_id, db)
    if pod.timer_paused_remaining is not None:
        pod.timer_paused_remaining += body.minutes * 60
    elif pod.timer_ends_at is not None:
        pod.timer_ends_at = _as_utc(pod.timer_ends_at) + timedelta(minutes=body.minutes)
    else:
        raise HTTPException(status_code=400, detail="Kein Timer gesetzt")

    return await _commit_and_broadcast(tournament_id, pod, db)
