import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.dependencies import require_admin, require_tournament_manager
from cobs.database import get_db
from cobs.logic.optimizer_settings import settings_for, stored_value
from cobs.models.tournament import Tournament
from cobs.models.user import User
from cobs.schemas.optimizer import OptimizerConfigResponse, OptimizerSettings

router = APIRouter(tags=["optimizer"])


@router.get("/optimizer-config/defaults", response_model=OptimizerSettings)
async def get_optimizer_defaults(admin: User = Depends(require_admin)):
    """The one shared set of optimizer defaults."""
    return OptimizerSettings()


async def _load_tournament(db: AsyncSession, tournament_id: uuid.UUID) -> Tournament:
    result = await db.execute(select(Tournament).where(Tournament.id == tournament_id))
    tournament = result.scalar_one_or_none()
    if not tournament:
        raise HTTPException(status_code=404, detail="Tournament not found")
    return tournament


def _response(tournament: Tournament) -> OptimizerConfigResponse:
    return OptimizerConfigResponse(
        values=settings_for(tournament),
        is_default=tournament.optimizer_config is None,
        defaults=OptimizerSettings(),
    )


@router.get(
    "/tournaments/{tournament_id}/optimizer-config",
    response_model=OptimizerConfigResponse,
)
async def get_tournament_optimizer_config(
    tournament_id: uuid.UUID,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    tournament = await _load_tournament(db, tournament_id)
    return _response(tournament)


@router.put(
    "/tournaments/{tournament_id}/optimizer-config",
    response_model=OptimizerConfigResponse,
)
async def put_tournament_optimizer_config(
    tournament_id: uuid.UUID,
    body: OptimizerSettings,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    """Replace the tournament's whole set; every field must be sent."""
    tournament = await _load_tournament(db, tournament_id)
    missing = [name for name in OptimizerSettings.model_fields if name not in body.model_fields_set]
    if missing:
        raise HTTPException(
            status_code=422,
            detail="; ".join(f"{name}: Field required" for name in missing),
        )
    tournament.optimizer_config = stored_value(body)
    response = _response(tournament)
    await db.commit()
    return response


@router.delete(
    "/tournaments/{tournament_id}/optimizer-config",
    response_model=OptimizerConfigResponse,
)
async def delete_tournament_optimizer_config(
    tournament_id: uuid.UUID,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    """Back to the shared defaults."""
    tournament = await _load_tournament(db, tournament_id)
    tournament.optimizer_config = None
    response = _response(tournament)
    await db.commit()
    return response
