import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from cobs.models.draft import DraftStatus


class DraftCreate(BaseModel):
    """Optimizer values come from the tournament, never from the request."""
    model_config = ConfigDict(extra="forbid")

    skip_photo_check: bool = False


class PodPlayerResponse(BaseModel):
    tournament_player_id: uuid.UUID
    username: str
    seat_number: int
    vote: str | None = None
    match_points: int = 0

    model_config = {"from_attributes": True}


class PodResponse(BaseModel):
    id: uuid.UUID
    pod_number: int
    pod_size: int
    cube_name: str
    cube_id: uuid.UUID
    timer_ends_at: datetime | None
    timer_paused_remaining: int | None = None
    players: list[PodPlayerResponse]

    model_config = {"from_attributes": True}


class DraftResponse(BaseModel):
    id: uuid.UUID
    round_number: int
    status: DraftStatus
    pods: list[PodResponse]

    model_config = {"from_attributes": True}
