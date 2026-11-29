from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.models.area import Area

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
