import uuid

from pydantic import BaseModel

from cobs.models.tournament import TournamentStatus
from cobs.schemas.common import PersonName, Username


class JoinLinkGuest(BaseModel):
    tournament_player_id: uuid.UUID
    username: str


class JoinLinkInfo(BaseModel):
    tournament_id: uuid.UUID
    tournament_name: str
    status: TournamentStatus
    is_casual: bool
    registration_open: bool
    guests: list[JoinLinkGuest]


class GuestJoinRequest(BaseModel):
    username: Username


class AccountJoinRequest(BaseModel):
    username: str
    password: str
    # Required only when the account is new; ignored for existing accounts.
    first_name: PersonName | None = None
    last_name: PersonName | None = None


class JoinLinkToken(BaseModel):
    join_token: str
