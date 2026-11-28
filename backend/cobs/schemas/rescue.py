from pydantic import BaseModel


class ConfirmRequest(BaseModel):
    force: bool = False
