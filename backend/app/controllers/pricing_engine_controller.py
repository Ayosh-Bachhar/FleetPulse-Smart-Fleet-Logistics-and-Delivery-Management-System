from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)

from app.core.access_control import (
    get_current_user,
    require_roles,
    require_csrf,
)
from app.models.user import Role, User

from app.schemas.pricing_engine_schemas import (
    OrderPriceResponse,
    PriceBreakdownResponse,
    PriceQuoteRequest,
    PricingRulesResponse,
)

from app.services.pricing_engine_service import (
    PricingConflictError,
    PricingNotFoundError,
    PricingPermissionError,
    PricingUnavailableError,
    calculate_missing_order_price,
    get_order_price,
    get_pricing_rules,
    quote_price,
)


# SRS F8 actors: Customer, Dispatcher.
router = APIRouter(
    prefix="/pricing",
    tags=["Pricing Engine"],
    dependencies=[
        Depends(
            require_roles(
                Role.CUSTOMER,
                Role.DISPATCHER,
            )
        )
    ],
)


PRICING_ERRORS = (
    PricingNotFoundError,
    PricingPermissionError,
    PricingConflictError,
    PricingUnavailableError,
)


def pricing_http_error(exc):
    if isinstance(exc, PricingNotFoundError):
        code = 404
    elif isinstance(exc, PricingPermissionError):
        code = 403
    elif isinstance(exc, PricingConflictError):
        code = 409
    else:
        code = 422

    detail = str(exc)

    if isinstance(exc, PricingUnavailableError):
        detail = (
            "The delivery charge could not be calculated. "
            f"{detail}"
        )

    return HTTPException(status_code=code, detail=detail)


@router.get(
    "/rules",
    response_model=PricingRulesResponse,
)
async def pricing_rules_endpoint():
    return await get_pricing_rules()


@router.post(
    "/quote",
    response_model=PriceBreakdownResponse,
    dependencies=[Depends(require_csrf)],
)
async def quote_price_endpoint(data: PriceQuoteRequest):
    try:
        return await quote_price(data)
    except PRICING_ERRORS as exc:
        raise pricing_http_error(exc) from exc


@router.get(
    "/orders/{order_id}",
    response_model=OrderPriceResponse,
)
async def get_order_price_endpoint(
    order_id: str,
    current_user: User = Depends(get_current_user),
):
    try:
        return await get_order_price(order_id, current_user)
    except PRICING_ERRORS as exc:
        raise pricing_http_error(exc) from exc


@router.post(
    "/orders/{order_id}",
    response_model=OrderPriceResponse,
    dependencies=[Depends(require_csrf)],
)
async def calculate_order_price_endpoint(
    order_id: str,
    current_user: User = Depends(get_current_user),
):
    try:
        return await calculate_missing_order_price(
            order_id,
            current_user,
        )
    except PRICING_ERRORS as exc:
        raise pricing_http_error(exc) from exc