import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cobs.auth.dependencies import get_current_user, require_admin
from cobs.auth.jwt import create_access_token, hash_password, verify_password
from cobs.database import get_db
from cobs.models.user import User
from cobs.schemas.auth import (
    ChangePasswordRequest,
    ImpersonateRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


async def find_user_by_login_name(db: AsyncSession, username: str) -> User | None:
    """Look up a user by the name typed at login or when joining.

    1. The name exactly as typed, so every login that worked before trimming
       was introduced still reaches the same account (e.g. legacy "Max ").
    2. The trimmed name.
    3. A stored name that equals the typed name once both are trimmed, if
       exactly one such account exists (legacy "Max " typing "Max").
    """
    result = await db.execute(
        select(User).where(User.username == username, User.is_guest.is_(False))
    )
    user = result.scalar_one_or_none()
    if user is not None:
        return user

    trimmed = username.strip()
    if trimmed != username:
        result = await db.execute(
            select(User).where(User.username == trimmed, User.is_guest.is_(False))
        )
        user = result.scalar_one_or_none()
        if user is not None:
            return user

    result = await db.execute(
        select(User).where(
            func.trim(User.username) == trimmed, User.is_guest.is_(False)
        )
    )
    matches = result.scalars().all()
    return matches[0] if len(matches) == 1 else None


async def username_taken(db: AsyncSession, username: str) -> bool:
    """True if any account's name equals `username` once both are trimmed."""
    result = await db.execute(
        select(User.id)
        .where(func.trim(User.username) == username.strip(), User.is_guest.is_(False))
        .limit(1)
    )
    return result.first() is not None


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    if await username_taken(db, body.username):
        raise HTTPException(status_code=409, detail="Username already taken")

    user = User(
        username=body.username,
        password_hash=hash_password(body.password),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(str(user.id), is_sysadmin=user.is_sysadmin)
    return TokenResponse(access_token=token, user_id=user.id, is_admin=user.is_sysadmin)


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = await find_user_by_login_name(db, body.username)

    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token(str(user.id), is_sysadmin=user.is_sysadmin)
    return TokenResponse(access_token=token, user_id=user.id, is_admin=user.is_sysadmin)


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(get_current_user)):
    return user


@router.post("/admin/setup", response_model=TokenResponse, status_code=201)
async def setup_admin(
    body: RegisterRequest,
    db: AsyncSession = Depends(get_db),
):
    """Create the first admin account. Only works if no admin exists yet."""
    result = await db.execute(select(User).where(User.is_sysadmin.is_(True)))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Admin already exists")
    if await username_taken(db, body.username):
        raise HTTPException(status_code=409, detail="Username already taken")

    user = User(
        username=body.username,
        password_hash=hash_password(body.password),
        is_sysadmin=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(str(user.id), is_sysadmin=True)
    return TokenResponse(access_token=token, user_id=user.id, is_admin=True)


@router.post("/impersonate", response_model=TokenResponse)
async def impersonate(
    body: ImpersonateRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.id == body.user_id))
    target = result.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    imp_token = create_access_token(
        str(admin.id),
        is_sysadmin=True,
        impersonating=str(target.id),
        expire_minutes=240,  # 4 hours
    )

    return TokenResponse(
        access_token=imp_token, user_id=target.id, is_admin=False
    )


@router.post("/change-password")
async def change_password(
    body: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Change the password. The current password is required, except when an
    admin is impersonating the user."""
    if not hasattr(user, "_real_admin_id"):
        if body.current_password is None or not verify_password(
            body.current_password, user.password_hash
        ):
            raise HTTPException(status_code=400, detail="Aktuelles Passwort ist falsch")
    user.password_hash = hash_password(body.new_password)
    await db.commit()
    return {"ok": True}
