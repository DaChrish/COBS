import uuid
from typing import Annotated

from pydantic import BaseModel, Field

from cobs.schemas.common import CubeName

MaxPlayers = Annotated[int, Field(ge=1)]


class CubeOwner(BaseModel):
    """Public view of a cube owner: never first or last name."""

    id: uuid.UUID
    username: str

    model_config = {"from_attributes": True}


class CubeCreate(BaseModel):
    cubecobra_id: str | None = None
    name: CubeName | None = None
    description: str = ""
    notes: str = ""
    image_url: str | None = None
    artist: str | None = None
    max_players: MaxPlayers | None = None
    owner_id: uuid.UUID | None = None


class CubeUpdate(BaseModel):
    cubecobra_id: str | None = None
    name: CubeName | None = None
    description: str | None = None
    notes: str | None = None
    image_url: str | None = None
    artist: str | None = None
    max_players: MaxPlayers | None = None
    # Omitted = unchanged, null = remove the owner (see model_fields_set).
    owner_id: uuid.UUID | None = None


class CubeResponse(BaseModel):
    id: uuid.UUID
    cubecobra_id: str | None = None
    name: str
    description: str
    notes: str
    image_url: str | None
    artist: str | None = None
    max_players: int | None = None
    owner: CubeOwner | None = None

    model_config = {"from_attributes": True}
