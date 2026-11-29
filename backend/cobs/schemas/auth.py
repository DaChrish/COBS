import uuid

from pydantic import BaseModel

from cobs.schemas.common import NewPassword, Username


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: Username
    password: NewPassword


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: uuid.UUID
    is_admin: bool


class UserResponse(BaseModel):
    id: uuid.UUID
    username: str
    is_admin: bool
    is_guest: bool = False
    guest_tournament_id: uuid.UUID | None = None

    model_config = {"from_attributes": True}


class ChangePasswordRequest(BaseModel):
    current_password: str | None = None
    new_password: NewPassword


class ImpersonateRequest(BaseModel):
    user_id: uuid.UUID
