"""Every permission check of COBS. Pure functions on (db, user, ...), no HTTP errors.

Roles are read from the database on each call, so removing a role applies to the
next request of the same token. Guests are never sysadmin, never in a role or team
and never own a cube: every check returns False (or empty) for them.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import exists, select, union
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.models.area import Area, AreaRole, AreaRoleType
from cobs.models.cube import Cube
from cobs.models.tournament import Tournament, TournamentTeamMember
from cobs.models.user import User


def is_sysadmin(user: User) -> bool:
    return bool(user.is_sysadmin) and not user.is_guest


async def would_remove_last_sysadmin(db: AsyncSession, user_id: uuid.UUID) -> bool:
    """True if taking the sysadmin role from `user_id` would leave no sysadmin.

    Locks the sysadmin rows (SELECT ... FOR UPDATE) before counting, so two
    sysadmins removing each other at the same time cannot both succeed. SQLite
    ignores the lock; it applies on PostgreSQL.

    Jeder künftige Weg, einen Account zu löschen oder zu entrechten, muss diese
    Funktion rufen.
    """
    rows = await db.execute(
        select(User.id).where(User.is_sysadmin).order_by(User.id).with_for_update()
    )
    return [row[0] for row in rows.all()] == [user_id]


async def area_roles_of(db: AsyncSession, user: User) -> dict[uuid.UUID, AreaRoleType]:
    if user.is_guest:
        return {}
    rows = await db.execute(
        select(AreaRole.area_id, AreaRole.role).where(AreaRole.user_id == user.id)
    )
    return {area_id: role for area_id, role in rows.all()}


async def _has_area_role(db: AsyncSession, user: User) -> bool:
    return bool(await db.scalar(select(exists().where(AreaRole.user_id == user.id))))


async def _in_any_team(db: AsyncSession, user: User) -> bool:
    return bool(
        await db.scalar(select(exists().where(TournamentTeamMember.user_id == user.id)))
    )


async def is_organizer(db: AsyncSession, user: User) -> bool:
    """Sysadmin or at least one area role (LEAD or TO, anywhere)."""
    if user.is_guest:
        return False
    return is_sysadmin(user) or await _has_area_role(db, user)


async def is_staff(db: AsyncSession, user: User) -> bool:
    """Organizer or in the team of at least one tournament."""
    if user.is_guest:
        return False
    return await is_organizer(db, user) or await _in_any_team(db, user)


async def _role_in_area(
    db: AsyncSession, user: User, area_id: uuid.UUID
) -> AreaRoleType | None:
    return await db.scalar(
        select(AreaRole.role).where(AreaRole.user_id == user.id, AreaRole.area_id == area_id)
    )


async def is_area_lead(db: AsyncSession, user: User, area_id: uuid.UUID) -> bool:
    if user.is_guest:
        return False
    if is_sysadmin(user):
        return True
    return await _role_in_area(db, user, area_id) == AreaRoleType.LEAD


async def may_create_in_area(db: AsyncSession, user: User, area_id: uuid.UUID) -> bool:
    if user.is_guest:
        return False
    if is_sysadmin(user):
        return True
    return await _role_in_area(db, user, area_id) in (AreaRoleType.LEAD, AreaRoleType.TO)


async def can_manage_tournament(
    db: AsyncSession, user: User, tournament_id: uuid.UUID
) -> bool | None:
    """True if the user manages the tournament; None if the tournament does not exist.

    Sysadmins get True and guests False, both without a query. Otherwise at most
    two queries: the tournament's area, then team row or LEAD row in that area.
    """
    if is_sysadmin(user):
        return True
    if user.is_guest:
        return False
    area_id = await db.scalar(select(Tournament.area_id).where(Tournament.id == tournament_id))
    if area_id is None:
        return None
    in_team = exists().where(
        TournamentTeamMember.tournament_id == tournament_id,
        TournamentTeamMember.user_id == user.id,
    )
    leads_area = exists().where(
        AreaRole.area_id == area_id,
        AreaRole.user_id == user.id,
        AreaRole.role == AreaRoleType.LEAD,
    )
    return bool(await db.scalar(select(in_team | leads_area)))


async def can_edit_cube(db: AsyncSession, user: User, cube: Cube) -> bool:
    """Organizer or owner of the cube."""
    if user.is_guest:
        return False
    if cube.owner_id is not None and cube.owner_id == user.id:
        return True
    return await is_organizer(db, user)


async def managed_tournament_ids(db: AsyncSession, user: User) -> set[uuid.UUID] | None:
    """Ids of all tournaments the user manages; None means all (sysadmins)."""
    if is_sysadmin(user):
        return None
    if user.is_guest:
        return set()
    team = select(TournamentTeamMember.tournament_id).where(
        TournamentTeamMember.user_id == user.id
    )
    led = (
        select(Tournament.id)
        .join(AreaRole, AreaRole.area_id == Tournament.area_id)
        .where(AreaRole.user_id == user.id, AreaRole.role == AreaRoleType.LEAD)
    )
    rows = await db.execute(union(team, led))
    return {row[0] for row in rows.all()}


@dataclass
class AccessInfo:
    is_sysadmin: bool
    is_staff: bool
    can_create_tournaments: bool
    # (area_id, area_name, role), sorted by area name
    area_roles: list[tuple[uuid.UUID, str, AreaRoleType]]


async def describe_access(db: AsyncSession, user: User) -> AccessInfo:
    if user.is_guest:
        return AccessInfo(
            is_sysadmin=False, is_staff=False, can_create_tournaments=False, area_roles=[]
        )
    rows = await db.execute(
        select(Area.id, Area.name, AreaRole.role)
        .join(AreaRole, AreaRole.area_id == Area.id)
        .where(AreaRole.user_id == user.id)
        .order_by(Area.name)
    )
    area_roles = [(area_id, name, role) for area_id, name, role in rows.all()]
    sysadmin = is_sysadmin(user)
    organizer = sysadmin or bool(area_roles)
    staff = organizer or await _in_any_team(db, user)
    return AccessInfo(
        is_sysadmin=sysadmin,
        is_staff=staff,
        can_create_tournaments=organizer,
        area_roles=area_roles,
    )
