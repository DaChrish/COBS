import uuid

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.jwt import decode_access_token
from cobs.database import get_db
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

    # Carry impersonation info if present
    impersonating_id = payload.get("impersonating")
    if impersonating_id:
        result = await db.execute(
            select(User).where(User.id == uuid.UUID(impersonating_id))
        )
        impersonated = result.scalar_one_or_none()
        if impersonated:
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
