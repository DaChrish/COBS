import uuid

from pydantic import BaseModel


class ConfirmRequest(BaseModel):
    force: bool = False


class PodCubeChange(BaseModel):
    cube_id: uuid.UUID
