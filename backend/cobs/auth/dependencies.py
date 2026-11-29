import uuid

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth import permissions
from cobs.auth.jwt import decode_access_token
from cobs.database import get_db
from cobs.models.area import Area
from cobs.models.cube import Cube
from cobs.models.user import User

security = HTTPBearer()

# Routes a guest may call although they carry no tournament_id of their own.
GUEST_OPEN_ROUTES: frozenset[str] = frozenset({"/auth/me", "/tournaments/mine"})


def _check_guest_scope(user: User, request: Request) -> None:
    """Default-deny for guests: only their own tournament and GUEST_OPEN_ROUTES."""
    route = request.scope.get("route")
    if route is not None and route.path in GUEST_OPEN_ROUTES:
        return
    raw_tid = request.path_params.get("tournament_id")
    if raw_tid is not None:
        try:
            if uuid.UUID(str(raw_tid)) == user.guest_tournament_id:
                return
        except ValueError:
            pass
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Gäste haben nur Zugriff auf ihr Turnier",
    )


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    user_id = payload.get("sub")
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    result = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    # Carry impersonation info if present. Only valid while the real user is
    # still a sysadmin; otherwise a removed sysadmin could act as anyone.
    impersonating_id = payload.get("impersonating")
    if impersonating_id:
        if not permissions.is_sysadmin(user):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
            )
        result = await db.execute(
            select(User).where(User.id == uuid.UUID(impersonating_id))
        )
        impersonated = result.scalar_one_or_none()
        if impersonated is None:
            # Never fall back to the sysadmin's own rights.
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
            )
        impersonated._real_admin_id = uuid.UUID(user_id)  # type: ignore[attr-defined]
        user = impersonated

    if user.is_guest:
        _check_guest_scope(user, request)
    return user


async def require_admin(
    user: User = Depends(get_current_user),
) -> User:
    if not user.is_sysadmin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin required")
    return user


# Order in every dependency below: token (401), guest scope (403) in
# get_current_user, then sysadmin passes without any further query, then the
# object is loaded (404), then the right is checked (403).


def _forbidden(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


async def require_sysadmin(
    user: User = Depends(get_current_user),
) -> User:
    if not permissions.is_sysadmin(user):
        raise _forbidden("Nur für Sysadmins")
    return user


async def require_staff(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    if permissions.is_sysadmin(user):
        return user
    if not await permissions.is_staff(db, user):
        raise _forbidden("Kein Zugriff auf die Verwaltung")
    return user


async def require_organizer(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    if permissions.is_sysadmin(user):
        return user
    if not await permissions.is_organizer(db, user):
        raise _forbidden("Nur für TOs und Bereichsleitungen")
    return user


async def require_tournament_manager(
    tournament_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    if permissions.is_sysadmin(user):
        return user
    allowed = await permissions.can_manage_tournament(db, user, tournament_id)
    if allowed is None:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if not allowed:
        raise _forbidden("Kein Zugriff auf dieses Turnier")
    return user


async def require_area_lead(
    area_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    if permissions.is_sysadmin(user):
        return user
    if await db.get(Area, area_id) is None:
        raise HTTPException(status_code=404, detail="Bereich nicht gefunden")
    if not await permissions.is_area_lead(db, user, area_id):
        raise _forbidden("Kein Zugriff auf diesen Bereich")
    return user


async def require_cube_editor(
    cube_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    if permissions.is_sysadmin(user):
        return user
    cube = await db.get(Cube, cube_id)
    if cube is None:
        raise HTTPException(status_code=404, detail="Cube not found")
    if not await permissions.can_edit_cube(db, user, cube):
        raise _forbidden("Kein Recht, diesen Cube zu bearbeiten")
    return user
