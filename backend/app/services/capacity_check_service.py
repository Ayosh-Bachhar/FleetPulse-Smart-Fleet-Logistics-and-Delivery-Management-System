from decimal import Decimal

from bson import ObjectId

from app.models.order import Order
from app.models.trip import Trip
from app.models.vehicle import Vehicle

from app.schemas.capacity_check_schemas import (
    CapacityCheckResponse,
    CapacityCheckStatus,
    CapacityOrderLine,
)


# F7 is the single owner of the capacity rule.
# F11 Dispatch calls ensure_load_fits() below, so the
# Capacity Check panel and the real dispatch can never
# disagree. F19 can reuse evaluate_load() for statistics.

VOLUME_NOT_CONFIGURED_MESSAGE = (
    "This vehicle has no volume capacity configured. "
    "Update it through Fleet Management first."
)

WEIGHT_EXCEEDED_MESSAGE = (
    "Total order weight exceeds vehicle capacity."
)

VOLUME_EXCEEDED_MESSAGE = (
    "Total order volume exceeds vehicle capacity."
)


class CapacityNotFoundError(Exception):
    pass


class CapacityCheckError(Exception):
    """Raised when a load is rejected."""


# ------------------------------------------------------------
# Pure helpers (no database). F11 and F19 reuse these.
# ------------------------------------------------------------

def to_decimal(value):
    # str() first so 0.1 + 0.2 adds up to exactly 0.3.
    return Decimal(str(value))


def sum_order_load(orders):
    """Return (total_weight_kg, total_volume_m3) as Decimals."""

    weight = sum(
        (to_decimal(order.weight_kg) for order in orders),
        Decimal("0"),
    )

    volume = sum(
        (to_decimal(order.volume_m3) for order in orders),
        Decimal("0"),
    )

    return weight, volume


def used_percent(total, limit):
    if limit is None or limit <= 0:
        return None

    return round(float(total / limit * 100), 1)


def evaluate_load(orders, vehicle):
    """
    Add up the weight and volume of the orders and compare
    them with the vehicle's limits. Never raises; returns
    every reason the load is rejected.
    """

    weight, volume = sum_order_load(orders)

    weight_limit = to_decimal(vehicle.capacity_kg)

    volume_limit = (
        to_decimal(vehicle.volume_capacity_m3)
        if vehicle.volume_capacity_m3 is not None
        else None
    )

    reasons = []

    # Same order of messages F11 always used.
    if volume_limit is None:
        reasons.append(VOLUME_NOT_CONFIGURED_MESSAGE)

    weight_within_limit = weight <= weight_limit

    if not weight_within_limit:
        reasons.append(WEIGHT_EXCEEDED_MESSAGE)

    volume_within_limit = (
        volume_limit is not None
        and volume <= volume_limit
    )

    if volume_limit is not None and not volume_within_limit:
        reasons.append(VOLUME_EXCEEDED_MESSAGE)

    return {
        "accepted": not reasons,
        "reasons": reasons,
        "total_weight_kg": round(float(weight), 3),
        "total_volume_m3": round(float(volume), 6),
        "capacity_kg": float(weight_limit),
        "volume_capacity_m3": (
            float(volume_limit)
            if volume_limit is not None
            else None
        ),
        "remaining_weight_kg": round(
            float(weight_limit - weight), 3
        ),
        "remaining_volume_m3": (
            round(float(volume_limit - volume), 6)
            if volume_limit is not None
            else None
        ),
        "weight_used_percent": used_percent(
            weight, weight_limit
        ),
        "volume_used_percent": used_percent(
            volume, volume_limit
        ),
        "weight_within_limit": weight_within_limit,
        "volume_within_limit": volume_within_limit,
    }


def ensure_load_fits(orders, vehicle):
    """
    Reject the load if either total exceeds its limit.
    Returns (total_weight_kg, total_volume_m3) when it fits.
    Used by F11 right before a trip is dispatched.
    """

    result = evaluate_load(orders, vehicle)

    if not result["accepted"]:
        raise CapacityCheckError(result["reasons"][0])

    return (
        result["total_weight_kg"],
        result["total_volume_m3"],
    )


def build_capacity_response(orders, vehicle, trip_id=None):
    result = evaluate_load(orders, vehicle)

    return CapacityCheckResponse(
        status=(
            CapacityCheckStatus.ACCEPTED
            if result["accepted"]
            else CapacityCheckStatus.REJECTED
        ),
        vehicle_id=str(vehicle.id),
        vehicle_registration=vehicle.registration_number,
        vehicle_type=vehicle.vehicle_type,
        vehicle_status=vehicle.status,
        trip_id=trip_id,
        order_count=len(orders),
        orders=[
            CapacityOrderLine(
                id=str(order.id),
                reference_code=order.reference_code,
                weight_kg=order.weight_kg,
                volume_m3=order.volume_m3,
                status=order.status,
            )
            for order in orders
        ],
        **result,
    )


# ------------------------------------------------------------
# Database helpers
# ------------------------------------------------------------

async def get_vehicle_document(vehicle_id):
    if not ObjectId.is_valid(str(vehicle_id)):
        raise CapacityNotFoundError("Vehicle not found.")

    vehicle = await Vehicle.get(ObjectId(str(vehicle_id)))

    if vehicle is None:
        raise CapacityNotFoundError("Vehicle not found.")

    return vehicle


async def get_order_documents(order_ids):
    orders = []

    for order_id in order_ids:
        order = await Order.get(ObjectId(str(order_id)))

        if order is None:
            raise CapacityNotFoundError(
                "One of the selected orders does not exist."
            )

        orders.append(order)

    return orders


# ------------------------------------------------------------
# Use cases
# ------------------------------------------------------------

async def check_load(data):
    """Check a planned load before it is dispatched."""

    vehicle = await get_vehicle_document(data.vehicle_id)
    orders = await get_order_documents(data.order_ids)

    return build_capacity_response(orders, vehicle)


async def check_trip_load(trip_id):
    """Re-check the orders already assigned to an F11 trip."""

    if not ObjectId.is_valid(trip_id):
        raise CapacityNotFoundError("Trip not found.")

    trip = await Trip.get(ObjectId(trip_id))

    if trip is None:
        raise CapacityNotFoundError("Trip not found.")

    vehicle = await get_vehicle_document(trip.vehicle_id)
    orders = await get_order_documents(trip.order_ids)

    return build_capacity_response(
        orders,
        vehicle,
        trip_id=str(trip.id),
    )