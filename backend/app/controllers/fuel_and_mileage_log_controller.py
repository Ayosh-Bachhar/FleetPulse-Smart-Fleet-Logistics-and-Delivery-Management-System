from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)

from app.core.access_control import (
    require_roles,
    require_csrf,
)
from app.models.user import Role, User

from app.schemas.fuel_and_mileage_log_schemas import (
    FuelLogCreate,
    FuelLogResponse,
    FuelLogListResponse,
    FuelLogSummary,
    EligibleTripResponse,
    FuelLimitsResponse,
)

from app.services.fuel_and_mileage_log_service import (
    FuelLogConflictError,
    FuelLogForbiddenError,
    FuelLogNotFoundError,
    FuelLogValidationError,
    create_fuel_log,
    get_fuel_limits,
    get_fuel_log,
    get_fuel_summary,
    list_eligible_trips,
    list_fuel_logs,
)


FUEL_ROLES = (Role.ADMIN, Role.DISPATCHER, Role.DRIVER)


router = APIRouter(
    prefix="/fuel-logs",
    tags=["Fuel and Mileage Log"],
)


def handle_fuel_error(exc):
    if isinstance(exc, FuelLogNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))

    if isinstance(exc, FuelLogForbiddenError):
        return HTTPException(status_code=403, detail=str(exc))

    if isinstance(exc, FuelLogConflictError):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )

    return HTTPException(status_code=422, detail=str(exc))


@router.get(
    "/limits",
    response_model=FuelLimitsResponse,
)
async def fuel_limits_endpoint(
    current_user: User = Depends(require_roles(*FUEL_ROLES)),
):
    return get_fuel_limits()


@router.get(
    "/eligible-trips",
    response_model=list[EligibleTripResponse],
)
async def eligible_trips_endpoint(
    current_user: User = Depends(require_roles(*FUEL_ROLES)),
):
    return await list_eligible_trips(current_user)


@router.get(
    "/summary",
    response_model=FuelLogSummary,
)
async def fuel_summary_endpoint(
    vehicle_id: str | None = Query(default=None, max_length=24),
    current_user: User = Depends(require_roles(*FUEL_ROLES)),
):
    try:
        return await get_fuel_summary(
            current_user,
            vehicle_id=vehicle_id,
        )
    except FuelLogNotFoundError as exc:
        raise handle_fuel_error(exc) from exc


@router.get(
    "",
    response_model=FuelLogListResponse,
)
async def list_fuel_logs_endpoint(
    vehicle_id: str | None = Query(default=None, max_length=24),
    unusual_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    current_user: User = Depends(require_roles(*FUEL_ROLES)),
):
    try:
        return await list_fuel_logs(
            current_user,
            vehicle_id=vehicle_id,
            unusual_only=unusual_only,
            page=page,
            page_size=page_size,
        )
    except FuelLogNotFoundError as exc:
        raise handle_fuel_error(exc) from exc


@router.get(
    "/{log_id}",
    response_model=FuelLogResponse,
)
async def get_fuel_log_endpoint(
    log_id: str,
    current_user: User = Depends(require_roles(*FUEL_ROLES)),
):
    try:
        return await get_fuel_log(log_id, current_user)
    except (
        FuelLogNotFoundError,
        FuelLogForbiddenError,
    ) as exc:
        raise handle_fuel_error(exc) from exc


@router.post(
    "",
    response_model=FuelLogResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
async def create_fuel_log_endpoint(
    data: FuelLogCreate,
    current_user: User = Depends(require_roles(*FUEL_ROLES)),
):
    try:
        return await create_fuel_log(data, current_user)
    except (
        FuelLogNotFoundError,
        FuelLogForbiddenError,
        FuelLogConflictError,
        FuelLogValidationError,
    ) as exc:
        raise handle_fuel_error(exc) from exc