from typing import Annotated

from pydantic import BaseModel, Field


class TimerSetRequest(BaseModel):
    minutes: Annotated[int, Field(ge=0, le=600)] | None  # None or 0 to clear
