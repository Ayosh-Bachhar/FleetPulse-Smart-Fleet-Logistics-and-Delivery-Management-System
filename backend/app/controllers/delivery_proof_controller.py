from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse

from app.core.access_control import (
    get_current_user,
    require_csrf,
    require_roles,
)
from app.models.user import Role, User

from app.schemas.delivery_proof_schemas import (
    DeliveryProofListResponse,
    DeliveryProofResponse,
    PendingDeliveryOrderListResponse,
)

from app.services.delivery_proof_service import (
    DeliveryProofConflictError,
    DeliveryProofNotFoundError,
    DeliveryProofPermissionError,
    DeliveryProofValidationError,
    get_order_delivery_proof,
    get_proof_photo,
    list_delivery_proofs,
    list_pending_deliveries,
    submit_delivery_proof,
)


# SRS F10 actor: Driver (uploads the photo).
# Staff and the order's customer can view the
# stored proof of a delivered order.
router = APIRouter(
    prefix="/delivery-proofs",
    tags=["Delivery Proof"],
    dependencies=[
        Depends(require_roles(
            Role.ADMIN,
            Role.DISPATCHER,
            Role.DRIVER,
            Role.CUSTOMER,
        )),
    ],
)


PROOF_ERRORS = (
    DeliveryProofNotFoundError,
    DeliveryProofPermissionError,
    DeliveryProofConflictError,
    DeliveryProofValidationError,
)


def proof_http_error(exc):
    if isinstance(exc, DeliveryProofNotFoundError):
        code = 404

    elif isinstance(exc, DeliveryProofPermissionError):
        code = 403

    elif isinstance(exc, DeliveryProofValidationError):
        code = 422

    else:
        code = 409

    return HTTPException(
        status_code=code,
        detail=str(exc),
    )


@router.get(
    "/pending-orders",
    response_model=PendingDeliveryOrderListResponse,
    dependencies=[
        Depends(require_roles(Role.DRIVER)),
    ],
)
async def list_pending_orders_endpoint(
    current_user: User = Depends(get_current_user),
):
    try:
        return await list_pending_deliveries(
            current_user
        )

    except PROOF_ERRORS as exc:
        raise proof_http_error(exc) from exc


@router.post(
    "/orders/{order_id}",
    response_model=DeliveryProofResponse,
    status_code=201,
    dependencies=[
        Depends(require_roles(Role.DRIVER)),
        Depends(require_csrf),
    ],
)
async def upload_delivery_proof_endpoint(
    order_id: str,
    photo: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    try:
        return await submit_delivery_proof(
            order_id,
            photo,
            current_user,
        )

    except PROOF_ERRORS as exc:
        raise proof_http_error(exc) from exc


@router.get(
    "",
    response_model=DeliveryProofListResponse,
)
async def list_delivery_proofs_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(
        default=10,
        ge=1,
        le=100,
    ),
    current_user: User = Depends(get_current_user),
):
    try:
        return await list_delivery_proofs(
            current_user,
            page=page,
            page_size=page_size,
        )

    except PROOF_ERRORS as exc:
        raise proof_http_error(exc) from exc


@router.get(
    "/orders/{order_id}",
    response_model=DeliveryProofResponse,
)
async def get_order_proof_endpoint(
    order_id: str,
    current_user: User = Depends(get_current_user),
):
    try:
        return await get_order_delivery_proof(
            order_id,
            current_user,
        )

    except PROOF_ERRORS as exc:
        raise proof_http_error(exc) from exc


@router.get("/{proof_id}/photo")
async def get_proof_photo_endpoint(
    proof_id: str,
    current_user: User = Depends(get_current_user),
):
    try:
        path, content_type = await get_proof_photo(
            proof_id,
            current_user,
        )

    except PROOF_ERRORS as exc:
        raise proof_http_error(exc) from exc

    return FileResponse(
        path,
        media_type=content_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )