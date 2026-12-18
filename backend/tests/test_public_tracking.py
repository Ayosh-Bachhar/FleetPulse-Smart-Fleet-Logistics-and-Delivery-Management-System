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
from app.controllers.public_tracking_controller import router

from app.models.order import OrderStatus
from app.models.position_update import GPSStatus
from app.models.trip import TripStatus
from app.models.user import Role

from app.schemas.public_tracking_schemas import (
    MyOrderTrackingResponse,
    PublicTrackingResponse,
)
from app.services import simulated_gps_service as gps
from app.services.public_tracking_service import (
    MY_ORDERS_LIMIT,
    TrackingNotFoundError,
    get_public_tracking,
    list_my_order_tracking,
    load_trip_parts,
    normalize_tracking_uuid,
    tracking_values,
    trip_is_active,
)


TRACKING_UUID = "3f2b8c4e-9a1d-4e5f-8b7c-1d2e3f4a5b6c"
ORDER_ID = "507f1f77bcf86cd799439040"
TRIP_ID = "507f1f77bcf86cd799439041"
USER_ID = "507f1f77bcf86cd799439042"

NOW = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)
ROUTE_VERSION = datetime(2030, 1, 1, 11, 0, tzinfo=timezone.utc)

SERVICE = "app.services.public_tracking_service"
CONTROLLER = "app.controllers.public_tracking_controller"


def geometry():
    # GeoJSON is [longitude, latitude].
    return {
        "type": "LineString",
        "coordinates": [
            [90.30, 23.80],
            [90.32, 23.80],
        ],
    }


def sample_order(**changes):
    values = dict(
        id=ObjectId(ORDER_ID),
        reference_code="FP-ABC123DEF456",
        customer_id=ObjectId(USER_ID),
        pickup_address="Warehouse, Tejgaon",
        delivery_address="House 1, Road 2, Gulshan",
        status=OrderStatus.OUT_FOR_DELIVERY,
        trip_id=ObjectId(TRIP_ID),
        delivered_at=None,
        public_tracking_uuid=TRACKING_UUID,
        created_at=NOW - timedelta(hours=3),
    )
    values.update(changes)

    return SimpleNamespace(**values)


def sample_trip(**changes):
    values = dict(
        id=ObjectId(TRIP_ID),
        status=TripStatus.DISPATCHED,
        eta_status="en_route",
        eta_at=NOW + timedelta(minutes=20),
        planned_arrival_at=NOW + timedelta(minutes=15),
        eta_remaining_km=6.5,
        eta_delay_minutes=5.0,
        is_delayed=False,
        eta_updated_at=NOW,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def sample_route(**changes):
    values = dict(
        trip_id=ObjectId(TRIP_ID),
        geometry=geometry(),
        distance_m=2_000,
        duration_s=10 * 60,
        calculated_at=ROUTE_VERSION,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def sample_position(status=GPSStatus.RUNNING, ratio=0.5):
    points = gps.parse_route_points(geometry())
    total_m = gps.route_length_m(points)

    return SimpleNamespace(
        trip_id=ObjectId(TRIP_ID),
        latitude=23.80,
        longitude=90.31,
        status=status,
        speed_kmh=30.0,
        progress_m=total_m * ratio,
        tick_count=10,
        route_calculated_at=ROUTE_VERSION,
        updated_at=NOW,
    )


def order_query(orders):
    query = MagicMock()
    query.sort.return_value = query
    query.limit.return_value = query
    query.to_list = AsyncMock(return_value=orders)

    return query


@contextmanager
def db_patches(
    order=None,
    trip=None,
    position=None,
    route=None,
):
    """
    Order, Trip, PositionUpdate and TripRoute lookups
    of the public tracking service.
    """
    with ExitStack() as stack:
        mocks = SimpleNamespace(
            order_find_one=stack.enter_context(patch(
                f"{SERVICE}.Order.find_one",
                new_callable=AsyncMock,
                return_value=order,
            )),
            trip_get=stack.enter_context(patch(
                f"{SERVICE}.Trip.get",
                new_callable=AsyncMock,
                return_value=trip,
            )),
            position_find_one=stack.enter_context(patch(
                f"{SERVICE}.PositionUpdate.find_one",
                new_callable=AsyncMock,
                return_value=position,
            )),
            route_find_one=stack.enter_context(patch(
                f"{SERVICE}.TripRoute.find_one",
                new_callable=AsyncMock,
                return_value=route,
            )),
        )

        yield mocks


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


# ---------------------------------------------------
# Tracking UUID
# ---------------------------------------------------

def test_valid_uuid_is_kept():
    assert (
        normalize_tracking_uuid(TRACKING_UUID)
        == TRACKING_UUID
    )


def test_uppercase_uuid_is_lowercased():
    assert (
        normalize_tracking_uuid(TRACKING_UUID.upper())
        == TRACKING_UUID
    )


def test_uuid_spaces_are_trimmed():
    assert (
        normalize_tracking_uuid(f"  {TRACKING_UUID} ")
        == TRACKING_UUID
    )


@pytest.mark.parametrize(
    "value",
    [
        "",
        "not-a-uuid",
        "12345",
        ORDER_ID,
        "FP-ABC123DEF456",
        TRACKING_UUID[:-1],
        None,
    ],
)
def test_invalid_uuid_returns_none(value):
    assert normalize_tracking_uuid(value) is None


# ---------------------------------------------------
# tracking_values (no database)
# ---------------------------------------------------

def test_trip_is_active_only_for_dispatched():
    assert trip_is_active(sample_trip()) is True
    assert trip_is_active(None) is False
    assert trip_is_active(
        sample_trip(status=TripStatus.COMPLETED)
    ) is False
    assert trip_is_active(
        sample_trip(status=TripStatus.CANCELLED)
    ) is False


def test_order_without_trip_has_no_eta():
    values = tracking_values(
        sample_order(
            status=OrderStatus.PLACED,
            trip_id=None,
        )
    )

    assert values["order_status"] == "placed"
    assert values["on_trip"] is False
    assert values["eta_status"] == "not_started"
    assert values["eta_at"] is None
    assert values["is_delayed"] is False
    assert values["vehicle_status"] is None
    assert values["progress_percent"] is None


def test_order_on_dispatched_trip_shows_f15_eta():
    trip = sample_trip()

    values = tracking_values(sample_order(), trip)

    assert values["on_trip"] is True
    assert values["eta_status"] == "en_route"
    assert values["eta_at"] == trip.eta_at
    assert values["planned_arrival_at"] == (
        trip.planned_arrival_at
    )
    assert values["eta_remaining_km"] == 6.5
    assert values["eta_delay_minutes"] == 5.0
    assert values["eta_updated_at"] == NOW


def test_delayed_trip_marks_order_delayed():
    values = tracking_values(
        sample_order(),
        sample_trip(is_delayed=True, eta_delay_minutes=25),
    )

    assert values["is_delayed"] is True
    assert values["eta_delay_minutes"] == 25


def test_position_adds_vehicle_status_and_progress():
    values = tracking_values(
        sample_order(),
        sample_trip(),
        sample_position(),
        42.5,
    )

    assert values["vehicle_status"] == "running"
    assert values["progress_percent"] == 42.5
    assert values["position_updated_at"] == NOW


def test_delivered_order_hides_eta_and_delay():
    delivered_at = NOW - timedelta(minutes=5)

    values = tracking_values(
        sample_order(
            status=OrderStatus.DELIVERED,
            delivered_at=delivered_at,
        ),
        sample_trip(is_delayed=True),
        sample_position(),
        80.0,
    )

    assert values["order_status"] == "delivered"
    assert values["delivered_at"] == delivered_at
    assert values["eta_at"] is None
    assert values["is_delayed"] is False
    assert values["vehicle_status"] is None
    assert values["progress_percent"] is None


def test_completed_trip_gives_no_eta():
    values = tracking_values(
        sample_order(),
        sample_trip(status=TripStatus.COMPLETED),
    )

    assert values["on_trip"] is False
    assert values["eta_status"] == "not_started"
    assert values["eta_at"] is None


def test_values_contain_no_private_details():
    values = tracking_values(
        sample_order(),
        sample_trip(),
        sample_position(),
        50.0,
    )

    for key in (
        "customer_id",
        "pickup_address",
        "delivery_address",
        "latitude",
        "longitude",
        "driver_id",
        "vehicle_id",
        "public_tracking_uuid",
    ):
        assert key not in values


def test_values_fit_public_response():
    response = PublicTrackingResponse(
        **tracking_values(
            sample_order(),
            sample_trip(),
            sample_position(),
            50.0,
        )
    )

    assert response.reference_code == "FP-ABC123DEF456"
    assert response.order_status == "out_for_delivery"


# ---------------------------------------------------
# load_trip_parts
# ---------------------------------------------------

def test_load_parts_without_trip_id():
    async def run():
        with db_patches() as mocks:
            parts = await load_trip_parts(
                sample_order(trip_id=None)
            )

        assert parts == (None, None, None)
        mocks.trip_get.assert_not_awaited()

    asyncio.run(run())


def test_load_parts_inactive_trip_skips_position():
    async def run():
        trip = sample_trip(status=TripStatus.COMPLETED)

        with db_patches(trip=trip) as mocks:
            parts = await load_trip_parts(sample_order())

        assert parts == (trip, None, None)
        mocks.position_find_one.assert_not_awaited()

    asyncio.run(run())


def test_load_parts_without_position():
    async def run():
        trip = sample_trip()

        with db_patches(trip=trip) as mocks:
            parts = await load_trip_parts(sample_order())

        assert parts == (trip, None, None)
        mocks.position_find_one.assert_awaited_once_with(
            {"trip_id": trip.id}
        )
        mocks.route_find_one.assert_not_awaited()

    asyncio.run(run())


def test_load_parts_calculates_progress():
    async def run():
        trip = sample_trip()
        position = sample_position(ratio=0.5)

        with db_patches(
            trip=trip,
            position=position,
            route=sample_route(),
        ):
            parts = await load_trip_parts(sample_order())

        assert parts[0] is trip
        assert parts[1] is position
        assert parts[2] == 50.0

    asyncio.run(run())


def test_load_parts_finished_simulation_is_100():
    async def run():
        with db_patches(
            trip=sample_trip(),
            position=sample_position(
                status=GPSStatus.FINISHED,
                ratio=0.9,
            ),
            route=sample_route(),
        ):
            parts = await load_trip_parts(sample_order())

        assert parts[2] == 100.0

    asyncio.run(run())


def test_load_parts_without_route_has_no_progress():
    async def run():
        position = sample_position()

        with db_patches(
            trip=sample_trip(),
            position=position,
            route=None,
        ):
            parts = await load_trip_parts(sample_order())

        assert parts[1] is position
        assert parts[2] is None

    asyncio.run(run())


def test_load_parts_broken_route_does_not_fail():
    async def run():
        broken = sample_route(
            geometry={"type": "Point", "coordinates": []}
        )

        with db_patches(
            trip=sample_trip(),
            position=sample_position(),
            route=broken,
        ):
            parts = await load_trip_parts(sample_order())

        assert parts[2] is None

    asyncio.run(run())


# ---------------------------------------------------
# get_public_tracking
# ---------------------------------------------------

def test_public_tracking_invalid_uuid_skips_database():
    async def run():
        with db_patches() as mocks:
            with pytest.raises(TrackingNotFoundError):
                await get_public_tracking("not-a-uuid")

        mocks.order_find_one.assert_not_awaited()

    asyncio.run(run())


def test_public_tracking_unknown_uuid():
    async def run():
        with db_patches(order=None):
            with pytest.raises(
                TrackingNotFoundError,
                match="Tracking link not found",
            ):
                await get_public_tracking(TRACKING_UUID)

    asyncio.run(run())


def test_public_tracking_searches_normalized_uuid():
    async def run():
        with db_patches(
            order=sample_order(
                status=OrderStatus.PLACED,
                trip_id=None,
            )
        ) as mocks:
            await get_public_tracking(
                TRACKING_UUID.upper()
            )

        mocks.order_find_one.assert_awaited_once_with(
            {"public_tracking_uuid": TRACKING_UUID}
        )

    asyncio.run(run())


def test_public_tracking_returns_status_and_eta():
    async def run():
        with db_patches(
            order=sample_order(),
            trip=sample_trip(),
            position=sample_position(ratio=0.25),
            route=sample_route(),
        ):
            result = await get_public_tracking(
                TRACKING_UUID
            )

        assert isinstance(result, PublicTrackingResponse)
        assert result.order_status == "out_for_delivery"
        assert result.eta_status == "en_route"
        assert result.eta_at == NOW + timedelta(minutes=20)
        assert result.progress_percent == 25.0
        assert result.vehicle_status == "running"

    asyncio.run(run())


# ---------------------------------------------------
# list_my_order_tracking
# ---------------------------------------------------

def test_my_orders_filters_by_customer():
    async def run():
        query = order_query([])
        user = SimpleNamespace(
            id=ObjectId(USER_ID),
            role=Role.CUSTOMER,
        )

        with patch(
            f"{SERVICE}.Order.find",
            return_value=query,
        ) as find:
            result = await list_my_order_tracking(user)

        find.assert_called_once_with(
            {"customer_id": ObjectId(USER_ID)}
        )
        query.sort.assert_called_once_with("-created_at")
        query.limit.assert_called_once_with(
            MY_ORDERS_LIMIT
        )
        assert result.items == []
        assert result.total == 0

    asyncio.run(run())


def test_my_orders_includes_every_status():
    async def run():
        orders = [
            sample_order(
                id=ObjectId(),
                status=OrderStatus.PLACED,
                trip_id=None,
            ),
            sample_order(),
            sample_order(
                id=ObjectId(),
                status=OrderStatus.DELIVERED,
                delivered_at=NOW,
            ),
        ]

        with patch(
            f"{SERVICE}.Order.find",
            return_value=order_query(orders),
        ), db_patches(
            trip=sample_trip(),
            position=sample_position(),
            route=sample_route(),
        ):
            result = await list_my_order_tracking(
                SimpleNamespace(
                    id=ObjectId(USER_ID),
                    role=Role.CUSTOMER,
                )
            )

        assert result.total == 3
        assert [item.order_status for item in result.items] == [
            "placed",
            "out_for_delivery",
            "delivered",
        ]
        assert result.items[0].eta_at is None
        assert result.items[1].eta_at is not None
        assert result.items[2].eta_at is None

    asyncio.run(run())


def test_my_orders_item_has_owner_details():
    async def run():
        with patch(
            f"{SERVICE}.Order.find",
            return_value=order_query([sample_order()]),
        ), db_patches(trip=sample_trip()):
            result = await list_my_order_tracking(
                SimpleNamespace(
                    id=ObjectId(USER_ID),
                    role=Role.CUSTOMER,
                )
            )

        item = result.items[0]

        assert isinstance(item, MyOrderTrackingResponse)
        assert item.order_id == ORDER_ID
        assert item.public_tracking_uuid == TRACKING_UUID
        assert item.delivery_address == (
            "House 1, Road 2, Gulshan"
        )
        assert item.pickup_address == "Warehouse, Tejgaon"

    asyncio.run(run())


# ---------------------------------------------------
# Public endpoint (no login)
# ---------------------------------------------------

def test_public_endpoint_works_without_login():
    async def run():
        with db_patches(
            order=sample_order(),
            trip=sample_trip(),
        ):
            response = await call_api(
                make_app(),
                f"/api/v1/tracking/{TRACKING_UUID}",
            )

        body = response.json()

        assert response.status_code == 200
        assert body["reference_code"] == "FP-ABC123DEF456"
        assert body["order_status"] == "out_for_delivery"
        assert body["eta_status"] == "en_route"
        assert body["eta_at"] is not None

    asyncio.run(run())


def test_public_endpoint_hides_private_fields():
    async def run():
        with db_patches(
            order=sample_order(),
            trip=sample_trip(),
            position=sample_position(),
            route=sample_route(),
        ):
            response = await call_api(
                make_app(),
                f"/api/v1/tracking/{TRACKING_UUID}",
            )

        body = response.json()

        assert response.status_code == 200

        for key in (
            "order_id",
            "customer_id",
            "pickup_address",
            "delivery_address",
            "public_tracking_uuid",
            "latitude",
            "longitude",
            "driver_name",
            "vehicle_registration",
        ):
            assert key not in body

    asyncio.run(run())


def test_public_endpoint_unknown_link_404():
    async def run():
        with db_patches(order=None):
            response = await call_api(
                make_app(),
                f"/api/v1/tracking/{TRACKING_UUID}",
            )

        assert response.status_code == 404
        assert response.json()["detail"] == (
            "Tracking link not found."
        )

    asyncio.run(run())


def test_public_endpoint_bad_uuid_404():
    async def run():
        with db_patches() as mocks:
            response = await call_api(
                make_app(),
                "/api/v1/tracking/not-a-real-link",
            )

        assert response.status_code == 404
        mocks.order_find_one.assert_not_awaited()

    asyncio.run(run())


@pytest.mark.parametrize(
    "role",
    [
        Role.ADMIN,
        Role.DISPATCHER,
        Role.DRIVER,
        Role.CUSTOMER,
    ],
)
def test_public_endpoint_same_for_logged_in_users(role):
    async def run():
        with db_patches(
            order=sample_order(
                status=OrderStatus.WAREHOUSE,
                trip_id=None,
            )
        ):
            response = await call_api(
                make_app(role),
                f"/api/v1/tracking/{TRACKING_UUID}",
            )

        assert response.status_code == 200
        assert response.json()["order_status"] == (
            "warehouse"
        )

    asyncio.run(run())


# ---------------------------------------------------
# MyOrders endpoint (Customer only)
# ---------------------------------------------------

def test_my_orders_endpoint_requires_login():
    async def run():
        response = await call_api(
            make_app(),
            "/api/v1/tracking/my-orders",
        )

        assert response.status_code == 401

    asyncio.run(run())


@pytest.mark.parametrize(
    "role",
    [Role.ADMIN, Role.DISPATCHER, Role.DRIVER],
)
def test_my_orders_endpoint_customer_only(role):
    async def run():
        response = await call_api(
            make_app(role),
            "/api/v1/tracking/my-orders",
        )

        assert response.status_code == 403

    asyncio.run(run())


def test_my_orders_endpoint_returns_customer_orders():
    async def run():
        with patch(
            f"{SERVICE}.Order.find",
            return_value=order_query([sample_order()]),
        ), db_patches(trip=sample_trip()):
            response = await call_api(
                make_app(Role.CUSTOMER),
                "/api/v1/tracking/my-orders",
            )

        body = response.json()

        assert response.status_code == 200
        assert body["total"] == 1
        assert body["items"][0]["public_tracking_uuid"] == (
            TRACKING_UUID
        )
        assert body["items"][0]["eta_status"] == "en_route"

    asyncio.run(run())


def test_my_orders_route_is_not_read_as_uuid():
    async def run():
        with patch(
            f"{CONTROLLER}.get_public_tracking",
            new_callable=AsyncMock,
        ) as public, patch(
            f"{CONTROLLER}.list_my_order_tracking",
            new_callable=AsyncMock,
            return_value={"items": [], "total": 0},
        ):
            response = await call_api(
                make_app(Role.CUSTOMER),
                "/api/v1/tracking/my-orders",
            )

        assert response.status_code == 200
        public.assert_not_awaited()

    asyncio.run(run())