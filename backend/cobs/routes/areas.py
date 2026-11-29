import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth import permissions
from cobs.auth.dependencies import require_area_lead, require_staff, require_sysadmin
from cobs.database import get_db
from cobs.models.area import Area, AreaRole, AreaRoleType
from cobs.models.tournament import Tournament
from cobs.models.user import User
from cobs.schemas.area import AreaCreate, AreaMember, AreaResponse, AreaRoleSet, AreaUpdate

router = APIRouter(prefix="/areas", tags=["areas"])


async def _load_area(db: AsyncSession, area_id: uuid.UUID) -> Area:
    # require_sysadmin and require_area_lead (for sysadmins) do not load the area.
    area = await db.get(Area, area_id)
    if area is None:
        raise HTTPException(status_code=404, detail="Bereich nicht gefunden")
    return area


async def _check_name_free(
    db: AsyncSession, name: str, own_id: uuid.UUID | None = None
) -> None:
    query = select(Area.id).where(func.lower(Area.name) == name.lower())
    if own_id is not None:
        query = query.where(Area.id != own_id)
    if await db.scalar(query) is not None:
        raise HTTPException(status_code=409, detail="Bereich gibt es schon")


async def _tournament_count(db: AsyncSession, area_id: uuid.UUID) -> int:
    return await db.scalar(
        select(func.count()).select_from(Tournament).where(Tournament.area_id == area_id)
    )


async def _area_response(db: AsyncSession, user: User, area: Area) -> AreaResponse:
    roles = await permissions.area_roles_of(db, user)
    return AreaResponse(
        id=area.id,
        name=area.name,
        is_default=area.is_default,
        tournament_count=await _tournament_count(db, area.id),
        my_role=roles.get(area.id),
    )


def _forbid_lead_change(sysadmin: bool) -> None:
    if not sysadmin:
        raise HTTPException(status_code=403, detail="Nur Sysadmins ernennen Bereichsleitungen")


async def _commit_name(db: AsyncSession) -> None:
    """Commit; a concurrent request that took the same name gives 409, not 500."""
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Bereich gibt es schon")


@router.get("", response_model=list[AreaResponse])
async def list_areas(
    user: User = Depends(require_staff),
    db: AsyncSession = Depends(get_db),
):
    """Sysadmins see every area, everyone else only the areas they have a role in."""
    roles = await permissions.area_roles_of(db, user)
    counts = (
        select(Tournament.area_id, func.count().label("n"))
        .group_by(Tournament.area_id)
        .subquery()
    )
    query = (
        select(Area, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.area_id == Area.id)
        .order_by(Area.name)
    )
    if not permissions.is_sysadmin(user):
        query = query.where(Area.id.in_(roles.keys()))
    rows = await db.execute(query)
    return [
        AreaResponse(
            id=area.id,
            name=area.name,
            is_default=area.is_default,
            tournament_count=count,
            my_role=roles.get(area.id),
        )
        for area, count in rows.all()
    ]


@router.post("", response_model=AreaResponse, status_code=201)
async def create_area(
    body: AreaCreate,
    user: User = Depends(require_sysadmin),
    db: AsyncSession = Depends(get_db),
):
    await _check_name_free(db, body.name)
    area = Area(name=body.name)
    db.add(area)
    await _commit_name(db)
    return await _area_response(db, user, area)


@router.patch("/{area_id}", response_model=AreaResponse)
async def update_area(
    area_id: uuid.UUID,
    body: AreaUpdate,
    user: User = Depends(require_sysadmin),
    db: AsyncSession = Depends(get_db),
):
    area = await _load_area(db, area_id)
    await _check_name_free(db, body.name, own_id=area.id)
    area.name = body.name
    await _commit_name(db)
    return await _area_response(db, user, area)


@router.delete("/{area_id}", status_code=204)
async def delete_area(
    area_id: uuid.UUID,
    user: User = Depends(require_sysadmin),
    db: AsyncSession = Depends(get_db),
):
    area = await _load_area(db, area_id)
    if area.is_default:
        raise HTTPException(status_code=409, detail="Standard-Bereich kann nicht gelöscht werden")
    if await _tournament_count(db, area.id):
        raise HTTPException(status_code=409, detail="Bereich hat noch Turniere")
    # ON DELETE CASCADE would remove the roles, but SQLite (tests) does not enforce
    # foreign keys, so delete them explicitly.
    await db.execute(delete(AreaRole).where(AreaRole.area_id == area.id))
    await db.delete(area)
    await db.commit()


def _member(user: User, role: AreaRoleType) -> AreaMember:
    return AreaMember(
        user_id=user.id,
        username=user.username,
        first_name=user.first_name,
        last_name=user.last_name,
        role=role,
    )


@router.get("/{area_id}/members", response_model=list[AreaMember])
async def list_members(
    area_id: uuid.UUID,
    user: User = Depends(require_area_lead),
    db: AsyncSession = Depends(get_db),
):
    """Leads first, then TOs, each by username."""
    await _load_area(db, area_id)
    rows = await db.execute(
        select(User, AreaRole.role)
        .join(AreaRole, AreaRole.user_id == User.id)
        .where(AreaRole.area_id == area_id)
        .order_by(
            case((AreaRole.role == AreaRoleType.LEAD, 0), else_=1),
            func.lower(User.username),
        )
    )
    return [_member(member, role) for member, role in rows.all()]


async def _role_row(db: AsyncSession, area_id: uuid.UUID, user_id: uuid.UUID) -> AreaRole | None:
    return await db.scalar(
        select(AreaRole).where(AreaRole.area_id == area_id, AreaRole.user_id == user_id)
    )


@router.put("/{area_id}/members/{user_id}", response_model=AreaMember)
async def set_member_role(
    area_id: uuid.UUID,
    user_id: uuid.UUID,
    body: AreaRoleSet,
    user: User = Depends(require_area_lead),
    db: AsyncSession = Depends(get_db),
):
    """Create the role or overwrite it: one role per person and area."""
    # Read before any rollback below expires the loaded objects.
    sysadmin = permissions.is_sysadmin(user)
    await _load_area(db, area_id)
    if body.role == AreaRoleType.LEAD:
        _forbid_lead_change(sysadmin)
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.is_guest:
        raise HTTPException(status_code=400, detail="Gäste können keine Rolle bekommen")
    member = _member(target, body.role)
    # Two tries: if a concurrent request inserted the row first (unique
    # constraint), overwrite that row like any existing one.
    for attempt in range(2):
        row = await _role_row(db, area_id, user_id)
        if row is None:
            db.add(AreaRole(area_id=area_id, user_id=user_id, role=body.role))
        else:
            if row.role == AreaRoleType.LEAD:
                _forbid_lead_change(sysadmin)
            row.role = body.role
        try:
            await db.commit()
            return member
        except IntegrityError:
            await db.rollback()
            if attempt:
                raise


@router.delete("/{area_id}/members/{user_id}", status_code=204)
async def remove_member_role(
    area_id: uuid.UUID,
    user_id: uuid.UUID,
    user: User = Depends(require_area_lead),
    db: AsyncSession = Depends(get_db),
):
    await _load_area(db, area_id)
    row = await _role_row(db, area_id, user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Keine Rolle in diesem Bereich")
    if row.role == AreaRoleType.LEAD:
        _forbid_lead_change(permissions.is_sysadmin(user))
    await db.delete(row)
    await db.commit()
