import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.dependencies import require_tournament_manager
from cobs.database import get_db
from cobs.models.tournament import Tournament, TournamentTeamMember
from cobs.models.user import User
from cobs.schemas.team import TeamAdd, TeamMember

router = APIRouter(prefix="/tournaments/{tournament_id}/team", tags=["team"])


async def _check_tournament(db: AsyncSession, tournament_id: uuid.UUID) -> None:
    # require_tournament_manager does not load the tournament for sysadmins.
    if await db.get(Tournament, tournament_id) is None:
        raise HTTPException(status_code=404, detail="Tournament not found")


async def _team(db: AsyncSession, tournament_id: uuid.UUID) -> list[TeamMember]:
    rows = await db.scalars(
        select(User)
        .join(TournamentTeamMember, TournamentTeamMember.user_id == User.id)
        .where(TournamentTeamMember.tournament_id == tournament_id)
        .order_by(func.lower(User.username))
    )
    return [
        TeamMember(
            user_id=member.id,
            username=member.username,
            first_name=member.first_name,
            last_name=member.last_name,
        )
        for member in rows.all()
    ]


@router.get("", response_model=list[TeamMember])
async def list_team(
    tournament_id: uuid.UUID,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    await _check_tournament(db, tournament_id)
    return await _team(db, tournament_id)


@router.post("", response_model=list[TeamMember], status_code=201)
async def add_team_member(
    tournament_id: uuid.UUID,
    body: TeamAdd,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    """Add an account to the team; already in the team leaves it unchanged."""
    await _check_tournament(db, tournament_id)
    target = await db.get(User, body.user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.is_guest:
        raise HTTPException(status_code=400, detail="Gäste können keine Rolle bekommen")
    existing = await db.scalar(
        select(TournamentTeamMember.id).where(
            TournamentTeamMember.tournament_id == tournament_id,
            TournamentTeamMember.user_id == target.id,
        )
    )
    if existing is None:
        db.add(TournamentTeamMember(tournament_id=tournament_id, user_id=target.id))
        await db.commit()
    return await _team(db, tournament_id)


@router.delete("/{user_id}", response_model=list[TeamMember])
async def remove_team_member(
    tournament_id: uuid.UUID,
    user_id: uuid.UUID,
    user: User = Depends(require_tournament_manager),
    db: AsyncSession = Depends(get_db),
):
    """Remove someone from the team (oneself included); the team is never empty."""
    await _check_tournament(db, tournament_id)
    # Lock the team rows (PostgreSQL) so two removals at once cannot empty the team.
    rows = await db.scalars(
        select(TournamentTeamMember)
        .where(TournamentTeamMember.tournament_id == tournament_id)
        .with_for_update()
    )
    team = rows.all()
    row = next((r for r in team if r.user_id == user_id), None)
    if row is None:
        raise HTTPException(status_code=404, detail="Nicht im Team")
    if len(team) == 1:
        raise HTTPException(status_code=409, detail="Team braucht mindestens eine Person")
    await db.delete(row)
    await db.commit()
    return await _team(db, tournament_id)
