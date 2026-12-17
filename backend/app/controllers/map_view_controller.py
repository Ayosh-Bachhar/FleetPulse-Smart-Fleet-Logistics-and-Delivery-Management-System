from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
)

from app.core.access_control import (
    get_current_user,
    require_roles,
)
from app.models.user import User, Role

from app.schemas.map_view_schemas import (
    MapTripDetailResponse,
    MapTripListResponse,
)

from app.services.map_view_service import (
    MapForbiddenError,
    MapNotFoundError,
    MapValidationError,
    get_map_trip,
    list_map_trips,
)


# SRS R16 actors: Admin, Dispatcher, Driver.
router = APIRouter(
    prefix="/map",
    tags=["Map View"],
    dependencies=[
        Depends(
            require_roles(
                Role.ADMIN,
                Role.DISPATCHER,
                Role.DRIVER,
            )
        ),
    ],
)


def map_http_error(exc):
    if isinstance(exc, MapForbiddenError):
        code = 403

    elif isinstance(exc, MapValidationError):
        code = 422

    else:
        code = 404

    return HTTPException(
        status_code=code,
        detail=str(exc),
    )


@router.get(
    "/trips",
    response_model=MapTripListResponse,
)
async def list_map_trips_endpoint(
    active_only: bool = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(
        default=100,
        ge=1,
        le=100,
    ),
    current_user: User = Depends(get_current_user),
):
    return await list_map_trips(
        current_user,
        active_only=active_only,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/trips/{trip_id}",
    response_model=MapTripDetailResponse,
)
async def get_map_trip_endpoint(
    trip_id: str,
    current_user: User = Depends(get_current_user),
):
    try:
        return await get_map_trip(
            trip_id,
            current_user,
        )

    except (
        MapNotFoundError,
        MapForbiddenError,
        MapValidationError,
    ) as exc:
        raise map_http_error(exc) from exc