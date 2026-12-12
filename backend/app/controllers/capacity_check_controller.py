from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)

from app.core.access_control import (
    require_roles,
    require_csrf,
)
from app.models.user import Role

from app.schemas.capacity_check_schemas import (
    CapacityCheckRequest,
    CapacityCheckResponse,
)

from app.services.capacity_check_service import (
    CapacityNotFoundError,
    check_load,
    check_trip_load,
)


# SRS F7 actor: Dispatcher.
router = APIRouter(
    prefix="/capacity-checks",
    tags=["Capacity Check"],
    dependencies=[
        Depends(require_roles(Role.DISPATCHER))
    ],
)


@router.post(
    "",
    response_model=CapacityCheckResponse,
    dependencies=[Depends(require_csrf)],
)
async def check_load_endpoint(
    data: CapacityCheckRequest,
):
    # Nothing is saved. The result says "accepted" or
    # "rejected" with the reasons; F11 enforces the same
    # rule and refuses a rejected load with 422.
    try:
        return await check_load(data)
    except CapacityNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.get(
    "/trips/{trip_id}",
    response_model=CapacityCheckResponse,
)
async def check_trip_load_endpoint(trip_id: str):
    try:
        return await check_trip_load(trip_id)
    except CapacityNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc