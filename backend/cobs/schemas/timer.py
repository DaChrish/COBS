from typing import Annotated

from pydantic import BaseModel, Field, field_validator


class TimerSetRequest(BaseModel):
    minutes: Annotated[int, Field(ge=0, le=600)] | None  # None or 0 to clear


class TimerAdjustRequest(BaseModel):
    minutes: int = Field(ge=-60, le=60)

    @field_validator("minutes")
    @classmethod
    def _not_zero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("darf nicht 0 sein")
        return v
