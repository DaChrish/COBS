import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth import permissions
from cobs.models.area import Area
from cobs.models.user import User

DEFAULT_AREA_NAME = "Standard"


async def get_default_area(db: AsyncSession) -> Area:
    """The default area. Created on first use if missing (fresh database, tests).

    Only flushes; the caller commits.
    """
    area = await db.scalar(select(Area).where(Area.is_default.is_(True)))
    if area is None:
        area = Area(name=DEFAULT_AREA_NAME, is_default=True)
        db.add(area)
        await db.flush()
    return area


async def resolve_area_for_create(
    db: AsyncSession, user: User, area_id: uuid.UUID | None
) -> Area:
    """The area a new tournament goes into.

    Given: it must exist and the user needs a role there (or be sysadmin).
    Omitted: sysadmins get the default area, others their only area with a role.
    """
    if area_id is not None:
        area = await db.get(Area, area_id)
        if area is None:
            raise HTTPException(status_code=404, detail="Bereich nicht gefunden")
        if not await permissions.may_create_in_area(db, user, area.id):
            raise HTTPException(status_code=403, detail="Kein Recht in diesem Bereich")
        return area

    if permissions.is_sysadmin(user):
        return await get_default_area(db)
    roles = await permissions.area_roles_of(db, user)
    if len(roles) != 1:
        raise HTTPException(status_code=422, detail="area_id: Bitte einen Bereich wählen")
    (only_area_id,) = roles
    return await db.get(Area, only_area_id)
