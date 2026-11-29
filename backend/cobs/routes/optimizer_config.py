from fastapi import APIRouter, Depends

from cobs.auth.dependencies import require_admin
from cobs.models.user import User
from cobs.schemas.optimizer import OptimizerSettings

router = APIRouter(tags=["optimizer"])


@router.get("/optimizer-config/defaults", response_model=OptimizerSettings)
async def get_optimizer_defaults(admin: User = Depends(require_admin)):
    """The one shared set of optimizer defaults."""
    return OptimizerSettings()
