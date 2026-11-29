import uuid

from pydantic import BaseModel


class TeamMember(BaseModel):
    user_id: uuid.UUID
    username: str
    first_name: str | None
    last_name: str | None


class TeamAdd(BaseModel):
    user_id: uuid.UUID
