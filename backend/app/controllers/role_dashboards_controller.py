from fastapi import APIRouter, Depends, HTTPException

from app.core.access_control import get_current_user
from app.models.user import User

from app.schemas.role_dashboards_schemas import (
    RoleDashboardResponse,
)

from app.services.role_dashboards_service import (
    DashboardForbiddenError,
    get_role_dashboard,
)


# SRS F19 controller: DashboardRouter.
# One endpoint for all four roles. The answer depends
# only on who is logged in.
router = APIRouter(
    prefix="/dashboard",
    tags=["Role Dashboards"],
)


@router.get(
    "",
    response_model=RoleDashboardResponse,
)
async def get_role_dashboard_endpoint(
    current_user: User = Depends(get_current_user),
):
    try:
        return await get_role_dashboard(current_user)

    except DashboardForbiddenError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        ) from exc