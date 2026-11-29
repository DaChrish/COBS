from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cobs.logic.optimizer import OptimizerConfig

AvoidPenaltyFormula = Literal["linear", "arccot", "arccot_norm", "cosine", "none"]

# The only defaults live in OptimizerConfig; this model reads them from there.
_DEFAULTS = OptimizerConfig()


class OptimizerSettings(BaseModel):
    """Optimizer values with their allowed ranges (all numbers finite)."""

    model_config = ConfigDict(extra="forbid")

    score_want: float = Field(default=_DEFAULTS.score_want, ge=0, le=100, allow_inf_nan=False)
    score_avoid: float = Field(default=_DEFAULTS.score_avoid, ge=-10000, le=0, allow_inf_nan=False)
    score_neutral: float = Field(default=_DEFAULTS.score_neutral, ge=-100, le=100, allow_inf_nan=False)
    early_round_bonus: float = Field(default=_DEFAULTS.early_round_bonus, ge=0, le=100, allow_inf_nan=False)
    lower_standing_bonus: float = Field(default=_DEFAULTS.lower_standing_bonus, ge=0, le=10, allow_inf_nan=False)
    repeat_avoid_multiplier: float = Field(default=_DEFAULTS.repeat_avoid_multiplier, ge=1, le=5, allow_inf_nan=False)
    avoid_penalty_scaling: float = Field(default=_DEFAULTS.avoid_penalty_scaling, ge=0, le=5, allow_inf_nan=False)
    avoid_penalty_formula: AvoidPenaltyFormula = _DEFAULTS.avoid_penalty_formula

    def optimizer_values(self) -> dict:
        """Only the eight optimizer fields, also when called on a subclass."""
        return self.model_dump(include=set(OptimizerSettings.model_fields))

    def to_config(self) -> OptimizerConfig:
        return OptimizerConfig(**self.optimizer_values())


class OptimizerConfigResponse(BaseModel):
    values: OptimizerSettings
    is_default: bool
    defaults: OptimizerSettings
