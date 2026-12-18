from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)

from app.core.access_control import (
    get_current_user,
    require_roles,
)
from app.models.user import User, Role

from app.schemas.public_tracking_schemas import (
    MyOrderTrackingListResponse,
    PublicTrackingResponse,
)

from app.services.public_tracking_service import (
    TrackingNotFoundError,
    get_public_tracking,
    list_my_order_tracking,
)


# SRS R17 actors: Customer, Public tracking visitor.
# No router-wide role check: the public endpoint
# must work without logging in.
router = APIRouter(
    prefix="/tracking",
    tags=["Public Tracking"],
)


# Declared before "/{tracking_uuid}" so that
# "my-orders" is not read as a tracking UUID.
@router.get(
    "/my-orders",
    response_model=MyOrderTrackingListResponse,
    dependencies=[
        Depends(require_roles(Role.CUSTOMER)),
    ],
)
async def list_my_orders_endpoint(
    current_user: User = Depends(get_current_user),
):
    return await list_my_order_tracking(current_user)


# Public: no login, no cookies, no CSRF (read-only).
@router.get(
    "/{tracking_uuid}",
    response_model=PublicTrackingResponse,
)
async def public_tracking_endpoint(
    tracking_uuid: str,
):
    try:
        return await get_public_tracking(tracking_uuid)

    except TrackingNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc