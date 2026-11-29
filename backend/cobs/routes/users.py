import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth import permissions
from cobs.auth.dependencies import require_staff, require_sysadmin
from cobs.database import get_db
from cobs.models.user import User
from cobs.schemas.area import SysadminSet, SysadminState, UserSummary

router = APIRouter(tags=["users"])

SEARCH_LIMIT = 20

# Trimmed before the length check, so " m " is too short. Use it as
# Annotated[SearchTerm, Query()]: with "= Query()" FastAPI skips the trimming.
SearchTerm = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


def _like_pattern(term: str) -> str:
    escaped = term.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@router.get("/users", response_model=list[UserSummary])
async def search_users(
    q: Annotated[SearchTerm, Query()],
    user: User = Depends(require_staff),
    db: AsyncSession = Depends(get_db),
):
    """At most 20 accounts (no guests) whose username or name contains `q`.

    Organizers search username, first and last name and see the names. Team
    helpers search usernames only and get null for both names.
    """
    # Helpers search usernames only, or they could guess real names by substring.
    show_names = await permissions.is_organizer(db, user)
    columns = (User.username, User.first_name, User.last_name) if show_names else (User.username,)
    pattern = _like_pattern(q)
    rows = await db.scalars(
        select(User)
        .where(
            User.is_guest.is_(False),
            or_(*(func.lower(column).like(pattern, escape="\\") for column in columns)),
        )
        .order_by(func.lower(User.username))
        .limit(SEARCH_LIMIT)
    )
    return [
        UserSummary(
            id=found.id,
            username=found.username,
            first_name=found.first_name if show_names else None,
            last_name=found.last_name if show_names else None,
        )
        for found in rows.all()
    ]


@router.get("/sysadmins", response_model=list[UserSummary])
async def list_sysadmins(
    user: User = Depends(require_sysadmin),
    db: AsyncSession = Depends(get_db),
):
    rows = await db.scalars(
        select(User).where(User.is_sysadmin).order_by(func.lower(User.username))
    )
    return rows.all()


@router.put("/users/{user_id}/sysadmin", response_model=SysadminState)
async def set_sysadmin(
    user_id: uuid.UUID,
    body: SysadminSet,
    user: User = Depends(require_sysadmin),
    db: AsyncSession = Depends(get_db),
):
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.is_guest:
        raise HTTPException(status_code=400, detail="Gäste können keine Rolle bekommen")
    if not body.is_sysadmin and await permissions.would_remove_last_sysadmin(db, user_id):
        raise HTTPException(status_code=409, detail="Es muss mindestens einen Sysadmin geben")
    target.is_sysadmin = body.is_sysadmin
    await db.commit()
    return SysadminState(
        id=target.id,
        username=target.username,
        first_name=target.first_name,
        last_name=target.last_name,
        is_sysadmin=target.is_sysadmin,
    )
