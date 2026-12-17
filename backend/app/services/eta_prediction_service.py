import logging
from datetime import datetime, timedelta, timezone

from bson import ObjectId

from app.models.driver import Driver
from app.models.order import Order
from app.models.position_update import (
    GPSStatus,
    PositionUpdate,
)
from app.models.trip import Trip, TripStatus
from app.models.trip_route import TripRoute
from app.models.user import Role
from app.models.vehicle import Vehicle

from app.schemas.eta_prediction_schemas import (
    CustomerOrderEtaListResponse,
    CustomerOrderEtaResponse,
    EtaTripListResponse,
    EtaTripResponse,
)

from app.services.simulated_gps_service import (
    GPSValidationError,
    driver_for_user,
    parse_route_points,
    route_length_m,
    same_route_version,
    utc_datetime,
)


logger = logging.getLogger(__name__)


# A trip is "delayed" when its ETA is more than this
# many minutes after the planned arrival time.
# Change this one number to make the rule stricter
# or more relaxed.
ETA_DELAY_THRESHOLD_MINUTES = 10

# An average speed below 1 km/h counts as zero:
# the vehicle is not really moving, so no ETA is
# calculated (this also avoids dividing by zero or
# by a tiny number that gives a date in year 9999).
MIN_MOVING_SPEED_KMH = 1.0


class EtaNotFoundError(Exception):
    pass


class EtaForbiddenError(Exception):
    pass


# ---------------------------------------------------
# Pure ETA calculation (no database)
# ---------------------------------------------------

def minutes_between(later, earlier):
    return (
        utc_datetime(later) - utc_datetime(earlier)
    ).total_seconds() / 60


def calculate_eta(
    *,
    route_distance_m,
    progress_ratio,
    started_at,
    planned_arrival_at,
    now,
    arrived_at=None,
):
    """
    F15 rule (SRS R15).

    remaining distance = F12 route distance not yet driven
    average speed      = distance driven / time since start
                         (pauses count, like a stopped truck)
    ETA                = now + remaining / average speed
    delay              = ETA - planned arrival
    delayed            = delay > threshold

    If the average speed is zero (or below 1 km/h),
    no ETA is calculated and there is no division.
    The trip can still be flagged as delayed when its
    planned arrival time has already passed.
    """
    now = utc_datetime(now)
    started_at = utc_datetime(started_at)
    planned_arrival_at = utc_datetime(planned_arrival_at)

    route_km = max(0.0, route_distance_m) / 1000
    progress = min(1.0, max(0.0, progress_ratio))

    travelled_km = route_km * progress
    remaining_km = max(0.0, route_km - travelled_km)

    elapsed_hours = max(
        0.0,
        (now - started_at).total_seconds(),
    ) / 3600

    if elapsed_hours > 0:
        average_speed_kmh = travelled_km / elapsed_hours
    else:
        average_speed_kmh = 0.0

    if progress >= 1:
        # The vehicle reached the last stop.
        arrival = utc_datetime(arrived_at or now)

        eta_status = "arrived"
        eta_at = arrival
        remaining_km = 0.0
        delay_minutes = minutes_between(
            arrival,
            planned_arrival_at,
        )

    elif average_speed_kmh < MIN_MOVING_SPEED_KMH:
        # Speed of zero: no calculation error,
        # no ETA until the vehicle moves.
        eta_status = "waiting"
        eta_at = None

        late_minutes = minutes_between(
            now,
            planned_arrival_at,
        )

        delay_minutes = (
            late_minutes if late_minutes > 0 else None
        )

    else:
        hours_left = remaining_km / average_speed_kmh

        eta_status = "en_route"
        eta_at = now + timedelta(hours=hours_left)
        delay_minutes = minutes_between(
            eta_at,
            planned_arrival_at,
        )

    is_delayed = (
        delay_minutes is not None
        and delay_minutes > ETA_DELAY_THRESHOLD_MINUTES
    )

    return {
        "eta_status": eta_status,
        "eta_at": eta_at,
        "eta_remaining_km": round(remaining_km, 3),
        "eta_average_speed_kmh": round(
            average_speed_kmh, 2
        ),
        "eta_delay_minutes": (
            round(delay_minutes, 1)
            if delay_minutes is not None
            else None
        ),
        "is_delayed": is_delayed,
    }


def position_progress(position, route):
    """
    How much of the route F14 has driven (0 to 1).
    """
    if position.status == GPSStatus.FINISHED:
        return 1.0

    points = parse_route_points(route.geometry)
    total_m = route_length_m(points)

    return min(
        1.0,
        max(0.0, position.progress_m / total_m),
    )


# ---------------------------------------------------
# Saving ETA results on the trip
# ---------------------------------------------------

async def save_trip_eta(trip_id, values):
    """
    Update only the F15 fields, and only while the
    trip is still Dispatched. A trip that F11 has
    just completed or cancelled is never changed.
    """
    await Trip.find_one(
        {
            "_id": trip_id,
            "status": TripStatus.DISPATCHED.value,
        }
    ).update({"$set": values})


async def begin_trip_eta(trip, route, now=None):
    """
    Called by F14 when a simulation starts from
    the beginning of the route.

    planned arrival = start time + F12 travel time
    """
    now = utc_datetime(now or datetime.now(timezone.utc))

    planned_arrival_at = now + timedelta(
        seconds=route.duration_s
    )

    values = calculate_eta(
        route_distance_m=route.distance_m,
        progress_ratio=0,
        started_at=now,
        planned_arrival_at=planned_arrival_at,
        now=now,
    )

    values.update({
        "eta_started_at": now,
        "planned_arrival_at": planned_arrival_at,
        "arrived_at": None,
        "eta_route_calculated_at": route.calculated_at,
        "eta_updated_at": now,
    })

    await save_trip_eta(trip.id, values)

    return values


async def clear_trip_eta(trip):
    """
    Called by F14 when a simulation is reset.
    """
    values = {
        "eta_status": "not_started",
        "eta_started_at": None,
        "planned_arrival_at": None,
        "eta_at": None,
        "eta_remaining_km": None,
        "eta_average_speed_kmh": None,
        "eta_delay_minutes": None,
        "is_delayed": False,
        "arrived_at": None,
        "eta_route_calculated_at": None,
        "eta_updated_at": datetime.now(timezone.utc),
    }

    await save_trip_eta(trip.id, values)

    return values


async def refresh_trip_eta(position, now=None):
    """
    Recalculate and save the ETA of one trip.
    Returns the saved values, or None when skipped.
    """
    now = utc_datetime(now or datetime.now(timezone.utc))

    trip = await Trip.get(position.trip_id)

    if (
        trip is None
        or trip.status != TripStatus.DISPATCHED
        or trip.eta_started_at is None
        or trip.planned_arrival_at is None
        or trip.eta_route_calculated_at is None
        or trip.eta_status == "arrived"
    ):
        return None

    route = await TripRoute.find_one(
        {"trip_id": trip.id}
    )

    # The route changed (F12 refresh or F13
    # optimization): F14 stops the simulation and
    # the ETA waits for a new start.
    if (
        route is None
        or not same_route_version(
            route.calculated_at,
            position.route_calculated_at,
        )
        or not same_route_version(
            route.calculated_at,
            trip.eta_route_calculated_at,
        )
    ):
        return None

    try:
        progress = position_progress(position, route)
    except GPSValidationError:
        return None

    values = calculate_eta(
        route_distance_m=route.distance_m,
        progress_ratio=progress,
        started_at=trip.eta_started_at,
        planned_arrival_at=trip.planned_arrival_at,
        now=now,
    )

    if values["eta_status"] == "arrived":
        values["arrived_at"] = now

    values["eta_updated_at"] = now

    await save_trip_eta(trip.id, values)

    return values


async def refresh_trip_etas(now=None):
    """
    Called by the F14 scheduler every five seconds,
    right after the vehicles move.

    Paused trips are included: their average speed
    drops, so their ETA moves later.
    """
    positions = await PositionUpdate.find({
        "status": {
            "$in": [
                GPSStatus.RUNNING.value,
                GPSStatus.PAUSED.value,
                GPSStatus.FINISHED.value,
            ]
        }
    }).to_list()

    for position in positions:
        try:
            await refresh_trip_eta(position, now)

        except Exception:
            logger.exception(
                "F15 ETA update failed for trip %s",
                position.trip_id,
            )


# ---------------------------------------------------
# Reading ETA results
# ---------------------------------------------------

def trip_eta_to_response(trip, vehicle=None, driver=None):
    return EtaTripResponse(
        trip_id=str(trip.id),
        vehicle_registration=(
            vehicle.registration_number
            if vehicle else "Unknown vehicle"
        ),
        driver_name=(
            driver.full_name
            if driver else "Unknown driver"
        ),
        order_count=len(trip.order_ids),
        trip_status=trip.status.value,
        eta_status=trip.eta_status,
        eta_started_at=trip.eta_started_at,
        planned_arrival_at=trip.planned_arrival_at,
        eta_at=trip.eta_at,
        eta_remaining_km=trip.eta_remaining_km,
        eta_average_speed_kmh=trip.eta_average_speed_kmh,
        eta_delay_minutes=trip.eta_delay_minutes,
        is_delayed=trip.is_delayed,
        delay_threshold_minutes=(
            ETA_DELAY_THRESHOLD_MINUTES
        ),
        arrived_at=trip.arrived_at,
        eta_updated_at=trip.eta_updated_at,
    )


async def trip_eta_with_names(trip):
    vehicle = await Vehicle.get(trip.vehicle_id)
    driver = await Driver.get(trip.driver_id)

    return trip_eta_to_response(trip, vehicle, driver)


async def list_trip_etas(
    current_user,
    page=1,
    page_size=100,
):
    """
    Dispatcher: every trip.
    Driver: only trips assigned to them.
    """
    filters = {}

    if current_user.role == Role.DRIVER:
        driver = await driver_for_user(current_user)

        if driver is None:
            return EtaTripListResponse(
                items=[],
                total=0,
                page=page,
                page_size=page_size,
            )

        filters["driver_id"] = driver.id

    query = Trip.find(filters)

    total = await query.count()

    trips = await (
        query.sort("-created_at")
        .skip((page - 1) * page_size)
        .limit(page_size)
        .to_list()
    )

    items = [
        await trip_eta_with_names(trip)
        for trip in trips
    ]

    return EtaTripListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_trip_eta(trip_id, current_user):
    if not ObjectId.is_valid(trip_id):
        raise EtaNotFoundError("Trip not found.")

    trip = await Trip.get(ObjectId(trip_id))

    if trip is None:
        raise EtaNotFoundError("Trip not found.")

    if current_user.role == Role.DRIVER:
        driver = await driver_for_user(current_user)

        if driver is None or driver.id != trip.driver_id:
            raise EtaForbiddenError(
                "This trip is not assigned to your "
                "Driver account."
            )

    return await trip_eta_with_names(trip)


def order_eta_to_response(order, trip=None):
    return CustomerOrderEtaResponse(
        order_id=str(order.id),
        reference_code=order.reference_code,
        delivery_address=order.delivery_address,
        order_status=order.status.value,
        delivered_at=order.delivered_at,
        trip_status=(
            trip.status.value if trip else None
        ),
        eta_status=(
            trip.eta_status if trip else "not_started"
        ),
        planned_arrival_at=(
            trip.planned_arrival_at if trip else None
        ),
        eta_at=trip.eta_at if trip else None,
        eta_remaining_km=(
            trip.eta_remaining_km if trip else None
        ),
        eta_delay_minutes=(
            trip.eta_delay_minutes if trip else None
        ),
        is_delayed=trip.is_delayed if trip else False,
        delay_threshold_minutes=(
            ETA_DELAY_THRESHOLD_MINUTES
        ),
        eta_updated_at=(
            trip.eta_updated_at if trip else None
        ),
    )


async def list_customer_order_etas(current_user):
    """
    Customer: own orders that are on a trip.
    """
    orders = await Order.find({
        "customer_id": current_user.id,
        "trip_id": {"$ne": None},
    }).sort("-created_at").limit(100).to_list()

    items = []

    for order in orders:
        trip = await Trip.get(order.trip_id)
        items.append(order_eta_to_response(order, trip))

    return CustomerOrderEtaListResponse(
        items=items,
        total=len(items),
    )