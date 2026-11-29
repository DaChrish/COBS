import uuid

from pydantic import BaseModel

from cobs.schemas.optimizer import OptimizerSettings


class SimulateDraftRequest(OptimizerSettings):
    label: str = ""
    round_number: int = 1
    # None => use the tournament seed (reproduces the real draft). An explicit
    # value overrides it for a fixed, shareable result.
    seed: int | None = None


class SimulateMultiRoundRequest(OptimizerSettings):
    num_rounds: int = 3
    swiss_rounds_per_draft: int = 3
    # None => use the tournament seed (reproduces the real draft + matches the
    # single sim by default). An explicit value overrides it.
    seed: int | None = None


class MultiRoundPlayer(BaseModel):
    username: str
    vote: str
    match_points: int


class MultiRoundPod(BaseModel):
    pod: int
    cube_name: str
    cube_id: str | None
    size: int
    players: list[MultiRoundPlayer]


class MultiRoundResult(BaseModel):
    round: int
    objective: float
    solver_status: str
    solver_time: float
    pods: list[MultiRoundPod]


class SimulateMultiRoundResponse(BaseModel):
    seed: int
    num_rounds: int
    player_count: int
    config: dict
    rounds: list[MultiRoundResult]


class SimulationResponse(BaseModel):
    id: uuid.UUID
    tournament_id: uuid.UUID
    label: str
    config: dict
    result: dict
    total_desired: int
    total_neutral: int
    total_avoid: int
    objective_score: float
    max_standings_diff: int
    player_count: int
    pod_count: int
    solver_time_ms: int
    created_at: str | None = None

    model_config = {"from_attributes": True}
