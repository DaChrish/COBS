import uuid

from pydantic import BaseModel

from cobs.models.area import AreaRoleType
from cobs.schemas.common import AreaName


class AreaCreate(BaseModel):
    name: AreaName


class AreaUpdate(BaseModel):
    name: AreaName


class AreaResponse(BaseModel):
    id: uuid.UUID
    name: str
    is_default: bool
    tournament_count: int
    # The caller's own role in this area; null for sysadmins without one.
    my_role: AreaRoleType | None


class AreaMember(BaseModel):
    user_id: uuid.UUID
    username: str
    first_name: str | None
    last_name: str | None
    role: AreaRoleType


class AreaRoleSet(BaseModel):
    role: AreaRoleType


class UserSummary(BaseModel):
    """Management view of an account; first and last name are never public."""

    id: uuid.UUID
    username: str
    first_name: str | None
    last_name: str | None

    model_config = {"from_attributes": True}


class SysadminSet(BaseModel):
    is_sysadmin: bool


class SysadminState(UserSummary):
    is_sysadmin: bool
