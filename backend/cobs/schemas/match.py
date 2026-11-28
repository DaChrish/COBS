import uuid
from typing import Self

from pydantic import BaseModel, Field, model_validator


class MatchResponse(BaseModel):
    id: uuid.UUID
    pod_id: uuid.UUID
    swiss_round: int
    table_number: int | None
    player1_id: uuid.UUID
    player1_username: str
    player2_id: uuid.UUID | None
    player2_username: str | None
    player1_wins: int
    player2_wins: int
    is_bye: bool
    reported: bool
    has_conflict: bool
    editable: bool = False
    p1_reported_p1_wins: int | None
    p1_reported_p2_wins: int | None
    p2_reported_p1_wins: int | None
    p2_reported_p2_wins: int | None

    model_config = {"from_attributes": True}


class GameScore(BaseModel):
    """Best-of-three result: 0-2 games per side; a 1-1 draw is allowed, 2-2 is not."""

    player1_wins: int = Field(ge=0, le=2)
    player2_wins: int = Field(ge=0, le=2)

    @model_validator(mode="after")
    def _not_two_two(self) -> Self:
        if self.player1_wins == 2 and self.player2_wins == 2:
            raise ValueError("Ergebnis 2-2 ist nicht möglich")
        return self


class MatchReportRequest(GameScore):
    pass


class MatchResolveRequest(GameScore):
    # Admin override: correct a result even though later rounds or drafts exist.
    force: bool = False
