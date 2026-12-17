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

from app.schemas.eta_prediction_schemas import (
    CustomerOrderEtaListResponse,
    EtaTripListResponse,
    EtaTripResponse,
)

from app.services.eta_prediction_service import (
    EtaForbiddenError,
    EtaNotFoundError,
    get_trip_eta,
    list_customer_order_etas,
    list_trip_etas,
)


# SRS R15 actors: Dispatcher, Driver, Customer (view).
router = APIRouter(
    prefix="/eta",
    tags=["ETA Prediction"],
    dependencies=[
        Depends(
            require_roles(
                Role.DISPATCHER,
                Role.DRIVER,
                Role.CUSTOMER,
            )
        ),
    ],
)


def eta_http_error(exc):
    if isinstance(exc, EtaForbiddenError):
        code = 403
    else:
        code = 404

    return HTTPException(
        status_code=code,
        detail=str(exc),
    )


@router.get(
    "/trips",
    response_model=EtaTripListResponse,
    dependencies=[
        Depends(
            require_roles(
                Role.DISPATCHER,
                Role.DRIVER,
            )
        ),
    ],
)
async def list_trip_etas_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(
        default=100,
        ge=1,
        le=100,
    ),
    current_user: User = Depends(get_current_user),
):
    return await list_trip_etas(
        current_user,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/trips/{trip_id}",
    response_model=EtaTripResponse,
    dependencies=[
        Depends(
            require_roles(
                Role.DISPATCHER,
                Role.DRIVER,
            )
        ),
    ],
)
async def get_trip_eta_endpoint(
    trip_id: str,
    current_user: User = Depends(get_current_user),
):
    try:
        return await get_trip_eta(
            trip_id,
            current_user,
        )

    except (EtaNotFoundError, EtaForbiddenError) as exc:
        raise eta_http_error(exc) from exc


@router.get(
    "/my-orders",
    response_model=CustomerOrderEtaListResponse,
    dependencies=[
        Depends(require_roles(Role.CUSTOMER)),
    ],
)
async def list_my_order_etas_endpoint(
    current_user: User = Depends(get_current_user),
):
    return await list_customer_order_etas(
        current_user
    )