import logging
from uuid import UUID

from app.models.order import Order, OrderStatus
from app.models.position_update import PositionUpdate
from app.models.trip import Trip, TripStatus
from app.models.trip_route import TripRoute

from app.schemas.public_tracking_schemas import (
    MyOrderTrackingListResponse,
    MyOrderTrackingResponse,
    PublicTrackingResponse,
)

from app.services.eta_prediction_service import (
    position_progress,
)


logger = logging.getLogger(__name__)


# MyOrders shows the newest orders first, at most this many.
MY_ORDERS_LIMIT = 100


class TrackingNotFoundError(Exception):
    pass


# ---------------------------------------------------
# Tracking link
# ---------------------------------------------------

def normalize_tracking_uuid(value):
    """
    Return the UUID in the same lowercase form that
    Order.public_tracking_uuid is saved in, or None
    when the value is not a valid UUID.
    """
    try:
        return str(UUID(str(value).strip()))
    except (ValueError, AttributeError, TypeError):
        return None


# ---------------------------------------------------
# Building the response (no database)
# ---------------------------------------------------

def trip_is_active(trip):
    return (
        trip is not None
        and trip.status == TripStatus.DISPATCHED
    )


def tracking_values(
    order,
    trip=None,
    position=None,
    progress_percent=None,
):
    """
    Status and ETA of one order.

    The ETA comes from F15 (saved on the trip). It is
    only shown while the order is not delivered and
    its trip is still dispatched.
    """
    delivered = order.status == OrderStatus.DELIVERED
    show_eta = (not delivered) and trip_is_active(trip)

    values = {
        "reference_code": order.reference_code,
        "order_status": order.status.value,
        "placed_at": order.created_at,
        "delivered_at": order.delivered_at,
        "on_trip": trip_is_active(trip),
        "eta_status": "not_started",
        "eta_at": None,
        "planned_arrival_at": None,
        "eta_remaining_km": None,
        "eta_delay_minutes": None,
        "is_delayed": False,
        "eta_updated_at": None,
        "vehicle_status": None,
        "progress_percent": None,
        "position_updated_at": None,
    }

    if not show_eta:
        return values

    values.update({
        "eta_status": trip.eta_status,
        "eta_at": trip.eta_at,
        "planned_arrival_at": trip.planned_arrival_at,
        "eta_remaining_km": trip.eta_remaining_km,
        "eta_delay_minutes": trip.eta_delay_minutes,
        "is_delayed": trip.is_delayed,
        "eta_updated_at": trip.eta_updated_at,
    })

    if position is not None:
        values.update({
            "vehicle_status": position.status.value,
            "progress_percent": progress_percent,
            "position_updated_at": position.updated_at,
        })

    return values


# ---------------------------------------------------
# Database reads
# ---------------------------------------------------

async def load_trip_parts(order):
    """
    The order's trip, its F14 position and the
    progress along the F12 route (0-100).
    """
    if order.trip_id is None:
        return None, None, None

    trip = await Trip.get(order.trip_id)

    if not trip_is_active(trip):
        return trip, None, None

    position = await PositionUpdate.find_one(
        {"trip_id": trip.id}
    )

    if position is None:
        return trip, None, None

    route = await TripRoute.find_one(
        {"trip_id": trip.id}
    )

    progress_percent = None

    if route is not None:
        try:
            progress_percent = round(
                position_progress(position, route) * 100,
                1,
            )
        except Exception:
            # A broken route must not break the
            # tracking page; the ETA is still shown.
            logger.warning(
                "Could not read route progress for trip %s",
                trip.id,
            )

    return trip, position, progress_percent


async def get_public_tracking(tracking_uuid):
    """
    Public: anyone with the order's UUID link.
    An unknown or badly formed link gives the same
    "not found" answer.
    """
    normalized = normalize_tracking_uuid(tracking_uuid)

    if normalized is None:
        raise TrackingNotFoundError(
            "Tracking link not found."
        )

    order = await Order.find_one(
        {"public_tracking_uuid": normalized}
    )

    if order is None:
        raise TrackingNotFoundError(
            "Tracking link not found."
        )

    trip, position, progress = await load_trip_parts(
        order
    )

    return PublicTrackingResponse(
        **tracking_values(order, trip, position, progress)
    )


async def list_my_order_tracking(current_user):
    """
    Customer: own orders with status, ETA and
    tracking link (MyOrders).
    """
    orders = await (
        Order.find({"customer_id": current_user.id})
        .sort("-created_at")
        .limit(MY_ORDERS_LIMIT)
        .to_list()
    )

    items = []

    for order in orders:
        trip, position, progress = await load_trip_parts(
            order
        )

        items.append(
            MyOrderTrackingResponse(
                **tracking_values(
                    order,
                    trip,
                    position,
                    progress,
                ),
                order_id=str(order.id),
                pickup_address=order.pickup_address,
                delivery_address=order.delivery_address,
                public_tracking_uuid=(
                    order.public_tracking_uuid
                ),
            )
        )

    return MyOrderTrackingListResponse(
        items=items,
        total=len(items),
    )