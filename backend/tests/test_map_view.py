import asyncio
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.access_control import get_current_user
from app.controllers.map_view_controller import router

from app.models.order import OrderStatus
from app.models.position_update import GPSStatus
from app.models.route import RouteStop
from app.models.trip import TripStatus
from app.models.user import Role

from app.schemas.map_view_schemas import (
    MapTripListResponse,
)
from app.services import simulated_gps_service as gps
from app.services.map_view_service import (
    MapForbiddenError,
    MapNotFoundError,
    MapValidationError,
    get_map_trip,
    list_map_trips,
    map_stops,
    route_points,
    trip_detail_to_response,
    trip_item_values,
    vehicle_position,
)


TRIP_ID = "507f1f77bcf86cd799439030"
USER_ID = "507f1f77bcf86cd799439031"
DRIVER_ID = "507f1f77bcf86cd799439032"
OTHER_DRIVER_ID = "507f1f77bcf86cd799439033"
VEHICLE_ID = "507f1f77bcf86cd799439034"
ORDER_ID = "507f1f77bcf86cd799439035"

NOW = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)
ROUTE_VERSION = datetime(2030, 1, 1, 11, 0, tzinfo=timezone.utc)

SERVICE = "app.services.map_view_service"
CONTROLLER = "app.controllers.map_view_controller"


def geometry():
    # GeoJSON is [longitude, latitude].
    return {
        "type": "LineString",
        "coordinates": [
            [90.30, 23.80],
            [90.31, 23.80],
            [90.32, 23.81],
        ],
    }


def sample_stops():
    return [
        RouteStop(
            order_id=ObjectId(ORDER_ID),
            kind="pickup",
            address="Warehouse, Tejgaon",
            latitude=23.80,
            longitude=90.30,
        ),
        RouteStop(
            order_id=ObjectId(ORDER_ID),
            kind="delivery",
            address="House 1, Gulshan",
            latitude=23.81,
            longitude=90.32,
        ),
    ]


def sample_route(**changes):
    values = dict(
        trip_id=ObjectId(TRIP_ID),
        stops=sample_stops(),
        geometry=geometry(),
        distance_m=4_000,
        duration_s=12 * 60,
        source="geoapify",
        calculated_at=ROUTE_VERSION,
        optimized_at=None,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def sample_trip(**changes):
    values = dict(
        id=ObjectId(TRIP_ID),
        driver_id=ObjectId(DRIVER_ID),
        vehicle_id=ObjectId(VEHICLE_ID),
        order_ids=[ObjectId(ORDER_ID)],
        status=TripStatus.DISPATCHED,
        eta_status="en_route",
        eta_at=NOW + timedelta(minutes=20),
        eta_delay_minutes=4.0,
        is_delayed=False,
        planned_arrival_at=NOW + timedelta(minutes=16),
        arrived_at=None,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def sample_position(status=GPSStatus.RUNNING, ratio=0.5):
    points = gps.parse_route_points(geometry())
    total_m = gps.route_length_m(points)
    progress_m = total_m * ratio

    latitude, longitude = gps.point_at_distance(
        points,
        progress_m,
    )

    return SimpleNamespace(
        trip_id=ObjectId(TRIP_ID),
        latitude=latitude,
        longitude=longitude,
        status=status,
        speed_kmh=30.0,
        progress_m=progress_m,
        tick_count=12,
        route_calculated_at=ROUTE_VERSION,
        updated_at=NOW,
    )


def sample_order(**changes):
    values = dict(
        id=ObjectId(ORDER_ID),
        reference_code="FP-MAP123",
        status=OrderStatus.OUT_FOR_DELIVERY,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def vehicle_doc():
    return SimpleNamespace(registration_number="DHA-11-2233")


def driver_doc():
    return SimpleNamespace(full_name="Rahim Uddin")


def detail(**trip_changes):
    return trip_detail_to_response(
        sample_trip(**trip_changes),
        sample_route(),
        sample_position(),
        vehicle_doc(),
        driver_doc(),
        {ORDER_ID: sample_order()},
    )


def make_app(role=None):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    if role is not None:
        app.dependency_overrides[
            get_current_user
        ] = lambda: SimpleNamespace(
            id=ObjectId(USER_ID),
            role=role,
        )

    return app


async def call_api(app, url):
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as http:
        return await http.get(url)


def trip_query(trips):
    query = MagicMock()
    query.count = AsyncMock(return_value=len(trips))
    query.sort.return_value = query
    query.skip.return_value = query
    query.limit.return_value = query
    query.to_list = AsyncMock(return_value=trips)

    return query


@contextmanager
def db_patches(route=None, position=None):
    """
    Vehicle, Driver, TripRoute and PositionUpdate
    lookups of load_trip_parts().
    """
    with ExitStack() as stack:
        stack.enter_context(patch(
            f"{SERVICE}.Vehicle.get",
            new_callable=AsyncMock,
            return_value=vehicle_doc(),
        ))
        stack.enter_context(patch(
            f"{SERVICE}.Driver.get",
            new_callable=AsyncMock,
            return_value=driver_doc(),
        ))
        stack.enter_context(patch(
            f"{SERVICE}.TripRoute.find_one",
            new_callable=AsyncMock,
            return_value=route,
        ))
        stack.enter_context(patch(
            f"{SERVICE}.PositionUpdate.find_one",
            new_callable=AsyncMock,
            return_value=position,
        ))

        yield


# ---------------------------------------------------
# Route line and stops
# ---------------------------------------------------

def test_route_points_are_latitude_longitude():
    points = route_points(sample_route())

    assert points[0] == [23.80, 90.30]
    assert points[-1] == [23.81, 90.32]
    assert len(points) == 3


def test_multilinestring_route_is_joined():
    route = sample_route(
        geometry={
            "type": "MultiLineString",
            "coordinates": [
                [[90.30, 23.80], [90.31, 23.80]],
                [[90.31, 23.80], [90.32, 23.81]],
            ],
        }
    )

    # The shared point is not repeated.
    assert len(route_points(route)) == 3


def test_stops_keep_saved_sequence():
    stops = map_stops(sample_route())

    assert [stop.sequence for stop in stops] == [1, 2]
    assert [stop.kind for stop in stops] == [
        "pickup",
        "delivery",
    ]
    assert stops[1].address == "House 1, Gulshan"
    assert stops[1].latitude == 23.81


def test_stops_show_order_reference_and_status():
    stops = map_stops(
        sample_route(),
        {ORDER_ID: sample_order()},
    )

    assert stops[0].order_id == ORDER_ID
    assert stops[0].order_reference == "FP-MAP123"
    assert stops[0].order_status == "out_for_delivery"


def test_stops_without_order_document():
    stops = map_stops(sample_route())

    assert stops[0].order_reference is None
    assert stops[0].order_status is None


def test_optimized_route_stop_order_is_used():
    stops = list(reversed(sample_stops()))

    result = map_stops(sample_route(stops=stops))

    assert result[0].kind == "delivery"
    assert result[0].sequence == 1


# ---------------------------------------------------
# Simulated vehicle position (F14)
# ---------------------------------------------------

def test_vehicle_position_from_f14():
    position = sample_position(ratio=0.5)

    vehicle = vehicle_position(
        sample_trip(),
        sample_route(),
        position,
    )

    assert vehicle.latitude == pytest.approx(position.latitude)
    assert vehicle.longitude == pytest.approx(position.longitude)
    assert vehicle.gps_status == "running"
    assert vehicle.progress_percent == pytest.approx(50, abs=0.1)
    assert vehicle.remaining_route_km == pytest.approx(2, abs=0.01)


def test_vehicle_not_started_stands_at_route_start():
    vehicle = vehicle_position(
        sample_trip(),
        sample_route(),
        None,
    )

    assert vehicle.gps_status == "not_started"
    assert vehicle.latitude == 23.80
    assert vehicle.longitude == 90.30
    assert vehicle.progress_percent == 0


def test_vehicle_finished_is_at_last_point():
    vehicle = vehicle_position(
        sample_trip(),
        sample_route(),
        sample_position(GPSStatus.FINISHED, ratio=1),
    )

    assert vehicle.gps_status == "finished"
    assert vehicle.latitude == pytest.approx(23.81)
    assert vehicle.longitude == pytest.approx(90.32)


def test_completed_trip_vehicle_shows_stopped():
    vehicle = vehicle_position(
        sample_trip(status=TripStatus.COMPLETED),
        sample_route(),
        sample_position(GPSStatus.PAUSED),
    )

    assert vehicle.gps_status == "stopped"


# ---------------------------------------------------
# Trip values and delay highlighting (F15)
# ---------------------------------------------------

def test_delayed_flag_comes_from_eta_service():
    values = trip_item_values(
        sample_trip(is_delayed=True, eta_delay_minutes=14),
        route=sample_route(),
    )

    assert values["is_delayed"] is True
    assert values["eta_delay_minutes"] == 14


def test_on_time_trip_is_not_highlighted():
    values = trip_item_values(
        sample_trip(),
        route=sample_route(),
    )

    assert values["is_delayed"] is False
    assert values["eta_status"] == "en_route"


def test_trip_without_route_has_no_marker():
    values = trip_item_values(sample_trip())

    assert values["route_available"] is False
    assert values["vehicle"] is None


def test_broken_route_has_no_marker():
    values = trip_item_values(
        sample_trip(),
        route=sample_route(
            geometry={"type": "Point", "coordinates": []}
        ),
    )

    assert values["route_available"] is False
    assert values["vehicle"] is None


def test_unknown_vehicle_and_driver_names():
    values = trip_item_values(sample_trip())

    assert values["vehicle_registration"] == "Unknown vehicle"
    assert values["driver_name"] == "Unknown driver"


def test_detail_contains_everything_the_map_draws():
    response = detail()

    assert response.trip_id == TRIP_ID
    assert response.vehicle_registration == "DHA-11-2233"
    assert response.driver_name == "Rahim Uddin"
    assert len(response.stops) == 2
    assert len(response.route_points) == 3
    assert response.vehicle.gps_status == "running"
    assert response.route_distance_km == 4
    assert response.route_duration_min == 12
    assert response.route_source == "geoapify"
    assert response.route_optimized is False
    assert response.delay_threshold_minutes == 10


def test_detail_marks_optimized_route():
    response = trip_detail_to_response(
        sample_trip(),
        sample_route(optimized_at=NOW),
    )

    assert response.route_optimized is True


def test_detail_keeps_delay_and_arrival_values():
    response = detail(
        is_delayed=True,
        eta_status="arrived",
        arrived_at=NOW,
        eta_delay_minutes=18,
    )

    assert response.is_delayed is True
    assert response.eta_status == "arrived"
    assert response.arrived_at == NOW
    assert response.planned_arrival_at == (
        NOW + timedelta(minutes=16)
    )


def test_detail_with_broken_route_is_validation_error():
    with pytest.raises(MapValidationError):
        trip_detail_to_response(
            sample_trip(),
            sample_route(
                geometry={"type": "Point", "coordinates": []}
            ),
        )


# ---------------------------------------------------
# Service: list and detail
# ---------------------------------------------------

def test_list_shows_active_trips_and_delayed_count():
    trips = [
        sample_trip(is_delayed=True),
        sample_trip(id=ObjectId(), is_delayed=False),
    ]

    async def run():
        with (
            patch(
                f"{SERVICE}.Trip.find",
                return_value=trip_query(trips),
            ) as find,
            db_patches(
                route=sample_route(),
                position=sample_position(),
            ),
        ):
            result = await list_map_trips(
                SimpleNamespace(role=Role.DISPATCHER),
            )

        find.assert_called_once_with(
            {"status": "dispatched"}
        )
        assert result.total == 2
        assert result.delayed_count == 1
        assert result.items[0].is_delayed is True
        assert result.items[0].vehicle.gps_status == "running"

    asyncio.run(run())


def test_list_all_trips_has_no_status_filter():
    async def run():
        with (
            patch(
                f"{SERVICE}.Trip.find",
                return_value=trip_query([]),
            ) as find,
            db_patches(),
        ):
            await list_map_trips(
                SimpleNamespace(role=Role.ADMIN),
                active_only=False,
            )

        find.assert_called_once_with({})

    asyncio.run(run())


def test_driver_list_is_limited_to_own_trips():
    async def run():
        with (
            patch(
                f"{SERVICE}.driver_for_user",
                new_callable=AsyncMock,
                return_value=SimpleNamespace(
                    id=ObjectId(DRIVER_ID)
                ),
            ),
            patch(
                f"{SERVICE}.Trip.find",
                return_value=trip_query([]),
            ) as find,
        ):
            await list_map_trips(
                SimpleNamespace(role=Role.DRIVER),
            )

        find.assert_called_once_with({
            "status": "dispatched",
            "driver_id": ObjectId(DRIVER_ID),
        })

    asyncio.run(run())


def test_driver_without_profile_sees_no_trips():
    async def run():
        with patch(
            f"{SERVICE}.driver_for_user",
            new_callable=AsyncMock,
            return_value=None,
        ):
            result = await list_map_trips(
                SimpleNamespace(role=Role.DRIVER),
            )

        assert result.items == []
        assert result.total == 0
        assert result.delayed_count == 0

    asyncio.run(run())


def test_list_trip_without_route_still_listed():
    async def run():
        with (
            patch(
                f"{SERVICE}.Trip.find",
                return_value=trip_query([sample_trip()]),
            ),
            db_patches(route=None),
        ):
            result = await list_map_trips(
                SimpleNamespace(role=Role.DISPATCHER),
            )

        assert result.items[0].route_available is False
        assert result.items[0].vehicle is None

    asyncio.run(run())


def test_invalid_trip_id_not_found():
    async def run():
        with pytest.raises(MapNotFoundError):
            await get_map_trip(
                "bad-id",
                SimpleNamespace(role=Role.DISPATCHER),
            )

    asyncio.run(run())


def test_missing_trip_not_found():
    async def run():
        with patch(
            f"{SERVICE}.Trip.get",
            new_callable=AsyncMock,
            return_value=None,
        ):
            with pytest.raises(MapNotFoundError):
                await get_map_trip(
                    TRIP_ID,
                    SimpleNamespace(role=Role.DISPATCHER),
                )

    asyncio.run(run())


def test_trip_without_route_not_found():
    async def run():
        with (
            patch(
                f"{SERVICE}.Trip.get",
                new_callable=AsyncMock,
                return_value=sample_trip(),
            ),
            db_patches(route=None),
        ):
            with pytest.raises(
                MapNotFoundError,
                match="F12",
            ):
                await get_map_trip(
                    TRIP_ID,
                    SimpleNamespace(role=Role.DISPATCHER),
                )

    asyncio.run(run())


def test_other_driver_cannot_open_trip_map():
    async def run():
        with (
            patch(
                f"{SERVICE}.Trip.get",
                new_callable=AsyncMock,
                return_value=sample_trip(),
            ),
            patch(
                f"{SERVICE}.driver_for_user",
                new_callable=AsyncMock,
                return_value=SimpleNamespace(
                    id=ObjectId(OTHER_DRIVER_ID)
                ),
            ),
        ):
            with pytest.raises(MapForbiddenError):
                await get_map_trip(
                    TRIP_ID,
                    SimpleNamespace(role=Role.DRIVER),
                )

    asyncio.run(run())


def test_assigned_driver_opens_trip_map():
    order_query = MagicMock()
    order_query.to_list = AsyncMock(
        return_value=[sample_order()]
    )

    async def run():
        with (
            patch(
                f"{SERVICE}.Trip.get",
                new_callable=AsyncMock,
                return_value=sample_trip(),
            ),
            patch(
                f"{SERVICE}.driver_for_user",
                new_callable=AsyncMock,
                return_value=SimpleNamespace(
                    id=ObjectId(DRIVER_ID)
                ),
            ),
            patch(
                f"{SERVICE}.Order.find",
                return_value=order_query,
            ),
            db_patches(
                route=sample_route(),
                position=sample_position(),
            ),
        ):
            response = await get_map_trip(
                TRIP_ID,
                SimpleNamespace(role=Role.DRIVER),
            )

        assert response.trip_id == TRIP_ID
        assert response.stops[1].order_reference == "FP-MAP123"
        assert response.vehicle.gps_status == "running"

    asyncio.run(run())


# ---------------------------------------------------
# API access (SRS: Admin, Dispatcher, Driver)
# ---------------------------------------------------

@pytest.mark.parametrize(
    "role",
    [Role.ADMIN, Role.DISPATCHER, Role.DRIVER],
)
def test_staff_can_list_map_trips(role):
    async def run():
        with patch(
            f"{CONTROLLER}.list_map_trips",
            new_callable=AsyncMock,
            return_value=MapTripListResponse(
                items=[],
                total=0,
                delayed_count=0,
            ),
        ) as mocked:
            response = await call_api(
                make_app(role),
                "/api/v1/map/trips?active_only=false",
            )

        assert response.status_code == 200
        assert mocked.await_args.kwargs["active_only"] is False

    asyncio.run(run())


def test_customer_cannot_use_map_view():
    async def run():
        app = make_app(Role.CUSTOMER)

        list_response = await call_api(
            app,
            "/api/v1/map/trips",
        )
        detail_response = await call_api(
            app,
            f"/api/v1/map/trips/{TRIP_ID}",
        )

        assert list_response.status_code == 403
        assert detail_response.status_code == 403

    asyncio.run(run())


def test_unauthenticated_user_rejected():
    async def run():
        response = await call_api(
            make_app(),
            "/api/v1/map/trips",
        )

        assert response.status_code == 401

    asyncio.run(run())


def test_dispatcher_can_open_trip_map():
    async def run():
        with patch(
            f"{CONTROLLER}.get_map_trip",
            new_callable=AsyncMock,
            return_value=detail(is_delayed=True),
        ):
            response = await call_api(
                make_app(Role.DISPATCHER),
                f"/api/v1/map/trips/{TRIP_ID}",
            )

        body = response.json()

        assert response.status_code == 200
        assert body["is_delayed"] is True
        assert body["route_points"][0] == [23.80, 90.30]
        assert body["stops"][0]["kind"] == "pickup"
        assert body["vehicle"]["gps_status"] == "running"

    asyncio.run(run())


@pytest.mark.parametrize(
    "error, code",
    [
        (MapNotFoundError("Trip not found."), 404),
        (MapForbiddenError("Not yours."), 403),
        (MapValidationError("Bad route."), 422),
    ],
)
def test_map_errors_map_to_http(error, code):
    async def run():
        with patch(
            f"{CONTROLLER}.get_map_trip",
            new_callable=AsyncMock,
            side_effect=error,
        ):
            response = await call_api(
                make_app(Role.DRIVER),
                f"/api/v1/map/trips/{TRIP_ID}",
            )

        assert response.status_code == code
        assert response.json()["detail"] == str(error)

    asyncio.run(run())