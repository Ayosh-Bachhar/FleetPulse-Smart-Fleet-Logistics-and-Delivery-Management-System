from bson import ObjectId

from app.models.driver import Driver
from app.models.order import Order
from app.models.position_update import PositionUpdate
from app.models.trip import Trip, TripStatus
from app.models.trip_route import TripRoute
from app.models.user import Role
from app.models.vehicle import Vehicle

from app.schemas.map_view_schemas import (
    MapStop,
    MapTripDetailResponse,
    MapTripItem,
    MapTripListResponse,
    MapVehiclePosition,
)

from app.services.eta_prediction_service import (
    ETA_DELAY_THRESHOLD_MINUTES,
)
from app.services.simulated_gps_service import (
    GPSValidationError,
    driver_for_user,
    parse_route_points,
    position_to_response,
)


class MapNotFoundError(Exception):
    pass


class MapForbiddenError(Exception):
    pass


class MapValidationError(Exception):
    pass


# ---------------------------------------------------
# Building blocks (no database)
# ---------------------------------------------------

def vehicle_position(trip, route, position=None):
    """
    Simulated vehicle position from F14.

    Uses F14's own position_to_response(), so the map
    shows exactly what Simulated GPS shows. Without a
    PositionUpdate the vehicle stands at the start of
    the route with status "not_started".
    """
    gps = position_to_response(trip, route, position)

    return MapVehiclePosition(
        latitude=gps.latitude,
        longitude=gps.longitude,
        gps_status=gps.status,
        speed_kmh=gps.speed_kmh,
        progress_percent=gps.progress_percent,
        remaining_route_km=gps.remaining_route_km,
        updated_at=gps.updated_at,
    )


def route_points(route):
    """
    F12/F13 GeoJSON geometry as [[lat, lng], ...].
    """
    return [
        [latitude, longitude]
        for latitude, longitude
        in parse_route_points(route.geometry)
    ]


def map_stops(route, orders_by_id=None):
    """
    Stops in the saved F12/F13 order.
    sequence starts at 1.
    """
    orders_by_id = orders_by_id or {}

    stops = []

    for index, stop in enumerate(route.stops, start=1):
        order = orders_by_id.get(str(stop.order_id))

        stops.append(
            MapStop(
                sequence=index,
                kind=stop.kind,
                address=stop.address,
                latitude=stop.latitude,
                longitude=stop.longitude,
                order_id=str(stop.order_id),
                order_reference=(
                    order.reference_code if order else None
                ),
                order_status=(
                    order.status.value if order else None
                ),
            )
        )

    return stops


def trip_item_values(
    trip,
    vehicle=None,
    driver=None,
    route=None,
    position=None,
):
    """
    Common fields of the list and detail responses.
    is_delayed comes from F15 (SRS: "Highlight trips
    flagged as delayed by the ETA service").
    """
    vehicle_marker = None

    if route is not None:
        try:
            vehicle_marker = vehicle_position(
                trip,
                route,
                position,
            )

        except GPSValidationError:
            vehicle_marker = None

    return dict(
        trip_id=str(trip.id),
        vehicle_registration=(
            vehicle.registration_number
            if vehicle else "Unknown vehicle"
        ),
        driver_name=(
            driver.full_name
            if driver else "Unknown driver"
        ),
        trip_status=trip.status.value,
        order_count=len(trip.order_ids),
        route_available=vehicle_marker is not None,
        vehicle=vehicle_marker,
        eta_status=trip.eta_status,
        eta_at=trip.eta_at,
        eta_delay_minutes=trip.eta_delay_minutes,
        is_delayed=trip.is_delayed,
    )


def trip_detail_to_response(
    trip,
    route,
    position=None,
    vehicle=None,
    driver=None,
    orders_by_id=None,
):
    try:
        points = route_points(route)

    except GPSValidationError as exc:
        raise MapValidationError(str(exc)) from exc

    values = trip_item_values(
        trip,
        vehicle,
        driver,
        route,
        position,
    )

    return MapTripDetailResponse(
        **values,
        stops=map_stops(route, orders_by_id),
        route_points=points,
        route_distance_km=round(
            route.distance_m / 1000, 3
        ),
        route_duration_min=round(
            route.duration_s / 60, 1
        ),
        route_source=route.source,
        route_optimized=(
            getattr(route, "optimized_at", None)
            is not None
        ),
        planned_arrival_at=trip.planned_arrival_at,
        arrived_at=trip.arrived_at,
        delay_threshold_minutes=(
            ETA_DELAY_THRESHOLD_MINUTES
        ),
    )


# ---------------------------------------------------
# Database helpers
# ---------------------------------------------------

async def load_trip_parts(trip):
    vehicle = await Vehicle.get(trip.vehicle_id)
    driver = await Driver.get(trip.driver_id)

    route = await TripRoute.find_one(
        {"trip_id": trip.id}
    )

    position = await PositionUpdate.find_one(
        {"trip_id": trip.id}
    )

    return vehicle, driver, route, position


async def orders_for_trip(trip):
    orders = await Order.find({
        "_id": {"$in": list(trip.order_ids)},
    }).to_list()

    return {
        str(order.id): order
        for order in orders
    }


# ---------------------------------------------------
# Use cases
# ---------------------------------------------------

async def list_map_trips(
    current_user,
    active_only=True,
    page=1,
    page_size=100,
):
    """
    Admin and Dispatcher: every trip.
    Driver: only trips assigned to them.
    active_only=True shows dispatched trips only.
    """
    filters = {}

    if active_only:
        filters["status"] = TripStatus.DISPATCHED.value

    if current_user.role == Role.DRIVER:
        driver = await driver_for_user(current_user)

        if driver is None:
            return MapTripListResponse(
                items=[],
                total=0,
                delayed_count=0,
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

    items = []

    for trip in trips:
        vehicle, driver, route, position = (
            await load_trip_parts(trip)
        )

        items.append(
            MapTripItem(
                **trip_item_values(
                    trip,
                    vehicle,
                    driver,
                    route,
                    position,
                )
            )
        )

    return MapTripListResponse(
        items=items,
        total=total,
        delayed_count=sum(
            1 for item in items if item.is_delayed
        ),
    )


async def get_map_trip(trip_id, current_user):
    if not ObjectId.is_valid(trip_id):
        raise MapNotFoundError("Trip not found.")

    trip = await Trip.get(ObjectId(trip_id))

    if trip is None:
        raise MapNotFoundError("Trip not found.")

    if current_user.role == Role.DRIVER:
        driver = await driver_for_user(current_user)

        if driver is None or driver.id != trip.driver_id:
            raise MapForbiddenError(
                "This trip is not assigned to your "
                "Driver account."
            )

    vehicle, driver, route, position = (
        await load_trip_parts(trip)
    )

    if route is None:
        raise MapNotFoundError(
            "No saved route exists. "
            "Calculate the route in F12 first."
        )

    orders_by_id = await orders_for_trip(trip)

    return trip_detail_to_response(
        trip,
        route,
        position,
        vehicle,
        driver,
        orders_by_id,
    )