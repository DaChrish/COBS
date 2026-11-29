import uuid
from datetime import datetime

from pydantic import BaseModel

from cobs.schemas.cube import CubeOwner


class CubeOverviewCube(BaseModel):
    """Public cube head: never the owner's first or last name."""

    id: uuid.UUID
    name: str
    description: str
    notes: str
    image_url: str | None
    artist: str | None = None
    owner: CubeOwner | None = None

    model_config = {"from_attributes": True}


class CubeUsage(BaseModel):
    """One pod of a finished tournament that drafted the cube."""

    tournament_id: uuid.UUID
    tournament_name: str
    date: datetime
    draft_round: int
    pod_number: int
    player_count: int


class CubeVotes(BaseModel):
    tournament_id: uuid.UUID
    tournament_name: str
    desired: int
    neutral: int
    avoid: int


class VoteTotals(BaseModel):
    desired: int
    neutral: int
    avoid: int


class CubeDeck(BaseModel):
    """One DECK photo; only the username, never real names."""

    rank: int
    username: str
    tournament_name: str
    draft_round: int
    pod_number: int
    url: str


class CubeTotals(BaseModel):
    tournaments: int
    pods: int
    players: int


class CubeOverview(BaseModel):
    cube: CubeOverviewCube
    usages: list[CubeUsage]
    votes: list[CubeVotes]
    vote_totals: VoteTotals
    decks: list[CubeDeck]
    totals: CubeTotals
