import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.access_control import get_current_user
from app.controllers.eta_prediction_controller import router

from app.models.order import OrderStatus
from app.models.position_update import GPSStatus
from app.models.trip import Trip, TripStatus
from app.models.user import Role

from app.services import eta_prediction_service as eta
from app.services import simulated_gps_service as gps
from app.services.eta_prediction_service import (
    ETA_DELAY_THRESHOLD_MINUTES,
    EtaForbiddenError,
    EtaNotFoundError,
    begin_trip_eta,
    calculate_eta,
    clear_trip_eta,
    get_trip_eta,
    list_trip_etas,
    order_eta_to_response,
    position_progress,
    refresh_trip_eta,
    refresh_trip_etas,
    save_trip_eta,
    trip_eta_to_response,
)


TRIP_ID = "507f1f77bcf86cd799439020"
USER_ID = "507f1f77bcf86cd799439021"
DRIVER_ID = "507f1f77bcf86cd799439022"
OTHER_DRIVER_ID = "507f1f77bcf86cd799439023"
VEHICLE_ID = "507f1f77bcf86cd799439024"
ORDER_ID = "507f1f77bcf86cd799439025"

NOW = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)
ROUTE_VERSION = datetime(2030, 1, 1, 11, 0, tzinfo=timezone.utc)

SERVICE = "app.services.eta_prediction_service"


def geometry():
    return {
        "type": "LineString",
        "coordinates": [
            [90.30, 23.80],
            [90.32, 23.80],
        ],
    }


def sample_route(**changes):
    values = dict(
        geometry=geometry(),
        distance_m=10_000,       # 10 km
        duration_s=20 * 60,      # F12 planned 20 minutes
        calculated_at=ROUTE_VERSION,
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
        eta_started_at=NOW - timedelta(minutes=10),
        planned_arrival_at=NOW + timedelta(minutes=10),
        eta_at=None,
        eta_remaining_km=None,
        eta_average_speed_kmh=None,
        eta_delay_minutes=None,
        is_delayed=False,
        arrived_at=None,
        eta_route_calculated_at=ROUTE_VERSION,
        eta_updated_at=None,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def sample_position(status=GPSStatus.RUNNING, ratio=0.5):
    points = gps.parse_route_points(geometry())
    total_m = gps.route_length_m(points)

    return SimpleNamespace(
        trip_id=ObjectId(TRIP_ID),
        status=status,
        progress_m=total_m * ratio,
        route_calculated_at=ROUTE_VERSION,
    )


def eta_values(**changes):
    values = dict(
        route_distance_m=10_000,
        progress_ratio=0.5,
        started_at=NOW - timedelta(minutes=10),
        planned_arrival_at=NOW + timedelta(minutes=10),
        now=NOW,
    )
    values.update(changes)

    return calculate_eta(**values)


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
# Model
# ---------------------------------------------------

def test_trip_eta_defaults_keep_old_trips_valid():
    trip = Trip.model_construct(
        order_ids=[ObjectId(ORDER_ID)],
    )

    assert trip.eta_status == "not_started"
    assert trip.is_delayed is False
    assert trip.eta_at is None
    assert trip.planned_arrival_at is None
    assert trip.eta_delay_minutes is None


def test_threshold_is_ten_minutes():
    assert ETA_DELAY_THRESHOLD_MINUTES == 10


# ---------------------------------------------------
# Pure ETA calculation
# ---------------------------------------------------

def test_eta_from_remaining_distance_and_average_speed():
    # 5 km in 10 minutes = 30 km/h.
    # 5 km left at 30 km/h = 10 minutes.
    result = eta_values()

    assert result["eta_status"] == "en_route"
    assert result["eta_average_speed_kmh"] == pytest.approx(30)
    assert result["eta_remaining_km"] == pytest.approx(5)
    assert result["eta_at"] == NOW + timedelta(minutes=10)
    assert result["eta_delay_minutes"] == pytest.approx(0)
    assert result["is_delayed"] is False


def test_slow_vehicle_is_flagged_delayed():
    # 2 km in 10 minutes = 12 km/h.
    # 8 km left = 40 minutes -> 30 minutes late.
    result = eta_values(progress_ratio=0.2)

    assert result["eta_average_speed_kmh"] == pytest.approx(12)
    assert result["eta_at"] == NOW + timedelta(minutes=40)
    assert result["eta_delay_minutes"] == pytest.approx(30)
    assert result["is_delayed"] is True


def test_delay_inside_threshold_is_not_flagged():
    # ETA 10 minutes after planned: exactly the
    # threshold, which is still on time.
    result = eta_values(
        planned_arrival_at=NOW,
    )

    assert result["eta_delay_minutes"] == pytest.approx(10)
    assert result["is_delayed"] is False


def test_delay_just_over_threshold_is_flagged():
    result = eta_values(
        planned_arrival_at=NOW - timedelta(minutes=1),
    )

    assert result["eta_delay_minutes"] == pytest.approx(11)
    assert result["is_delayed"] is True


def test_early_vehicle_has_negative_delay():
    result = eta_values(
        planned_arrival_at=NOW + timedelta(minutes=30),
    )

    assert result["eta_delay_minutes"] == pytest.approx(-20)
    assert result["is_delayed"] is False


def test_zero_speed_has_no_eta_and_no_error():
    result = eta_values(progress_ratio=0)

    assert result["eta_status"] == "waiting"
    assert result["eta_at"] is None
    assert result["eta_average_speed_kmh"] == 0
    assert result["eta_remaining_km"] == pytest.approx(10)
    assert result["eta_delay_minutes"] is None
    assert result["is_delayed"] is False


def test_zero_elapsed_time_has_no_error():
    result = eta_values(
        progress_ratio=0,
        started_at=NOW,
    )

    assert result["eta_status"] == "waiting"
    assert result["eta_at"] is None


def test_start_time_in_future_has_no_error():
    result = eta_values(
        started_at=NOW + timedelta(minutes=5),
    )

    assert result["eta_status"] == "waiting"
    assert result["eta_average_speed_kmh"] == 0


def test_speed_below_one_kmh_counts_as_zero():
    # 10 metres in 10 minutes = 0.06 km/h.
    result = eta_values(progress_ratio=0.001)

    assert result["eta_status"] == "waiting"
    assert result["eta_at"] is None


def test_stopped_vehicle_past_planned_arrival_is_delayed():
    result = eta_values(
        progress_ratio=0,
        planned_arrival_at=NOW - timedelta(minutes=15),
    )

    assert result["eta_status"] == "waiting"
    assert result["eta_delay_minutes"] == pytest.approx(15)
    assert result["is_delayed"] is True


def test_stopped_vehicle_slightly_late_is_not_delayed():
    result = eta_values(
        progress_ratio=0,
        planned_arrival_at=NOW - timedelta(minutes=5),
    )

    assert result["eta_delay_minutes"] == pytest.approx(5)
    assert result["is_delayed"] is False


def test_arrived_on_time():
    result = eta_values(
        progress_ratio=1,
        arrived_at=NOW,
    )

    assert result["eta_status"] == "arrived"
    assert result["eta_at"] == NOW
    assert result["eta_remaining_km"] == 0
    assert result["eta_delay_minutes"] == pytest.approx(-10)
    assert result["is_delayed"] is False


def test_arrived_late_keeps_final_delay():
    result = eta_values(
        progress_ratio=1,
        planned_arrival_at=NOW - timedelta(minutes=25),
    )

    assert result["eta_status"] == "arrived"
    assert result["eta_delay_minutes"] == pytest.approx(25)
    assert result["is_delayed"] is True


def test_progress_is_clamped():
    over = eta_values(progress_ratio=1.5)
    under = eta_values(progress_ratio=-1)

    assert over["eta_status"] == "arrived"
    assert under["eta_status"] == "waiting"
    assert under["eta_remaining_km"] == pytest.approx(10)


def test_naive_mongo_datetimes_are_accepted():
    result = eta_values(
        started_at=(NOW - timedelta(minutes=10)).replace(
            tzinfo=None
        ),
        planned_arrival_at=(
            NOW + timedelta(minutes=10)
        ).replace(tzinfo=None),
        now=NOW.replace(tzinfo=None),
    )

    assert result["eta_at"] == NOW + timedelta(minutes=10)


def test_zero_length_route_arrives_without_error():
    result = eta_values(
        route_distance_m=0,
        progress_ratio=1,
    )

    assert result["eta_status"] == "arrived"
    assert result["eta_remaining_km"] == 0


# ---------------------------------------------------
# Progress from F14
# ---------------------------------------------------

def test_position_progress_half_way():
    progress = position_progress(
        sample_position(ratio=0.5),
        sample_route(),
    )

    assert progress == pytest.approx(0.5)


def test_finished_position_is_full_progress():
    progress = position_progress(
        sample_position(GPSStatus.FINISHED, ratio=0.2),
        sample_route(),
    )

    assert progress == 1.0


# ---------------------------------------------------
# Saving on the trip
# ---------------------------------------------------

def test_save_only_updates_dispatched_trip():
    async def run():
        query = MagicMock()
        query.update = AsyncMock()

        with patch(
            f"{SERVICE}.Trip.find_one",
            return_value=query,
        ) as find_one:
            await save_trip_eta(
                ObjectId(TRIP_ID),
                {"is_delayed": True},
            )

        filters = find_one.call_args.args[0]

        assert filters["_id"] == ObjectId(TRIP_ID)
        assert filters["status"] == "dispatched"
        query.update.assert_awaited_once_with(
            {"$set": {"is_delayed": True}}
        )

    asyncio.run(run())


def test_begin_sets_planned_arrival_from_f12_duration():
    async def run():
        with patch(
            f"{SERVICE}.save_trip_eta",
            new_callable=AsyncMock,
        ) as save:
            values = await begin_trip_eta(
                sample_trip(),
                sample_route(),
                NOW,
            )

        assert values["eta_started_at"] == NOW
        assert values["planned_arrival_at"] == (
            NOW + timedelta(minutes=20)
        )
        assert values["eta_status"] == "waiting"
        assert values["is_delayed"] is False
        assert values["arrived_at"] is None
        assert values["eta_route_calculated_at"] == ROUTE_VERSION

        save.assert_awaited_once()

    asyncio.run(run())


def test_clear_resets_every_eta_field():
    async def run():
        with patch(
            f"{SERVICE}.save_trip_eta",
            new_callable=AsyncMock,
        ) as save:
            values = await clear_trip_eta(sample_trip())

        assert values["eta_status"] == "not_started"
        assert values["is_delayed"] is False
        assert values["eta_started_at"] is None
        assert values["planned_arrival_at"] is None
        assert values["eta_at"] is None
        assert values["eta_delay_minutes"] is None

        save.assert_awaited_once()

    asyncio.run(run())


def refresh_with(trip, route, position=None):
    async def run():
        with (
            patch(
                f"{SERVICE}.Trip.get",
                new_callable=AsyncMock,
                return_value=trip,
            ),
            patch(
                f"{SERVICE}.TripRoute.find_one",
                new_callable=AsyncMock,
                return_value=route,
            ),
            patch(
                f"{SERVICE}.save_trip_eta",
                new_callable=AsyncMock,
            ) as save,
        ):
            result = await refresh_trip_eta(
                position or sample_position(),
                NOW,
            )

        return result, save

    return asyncio.run(run())


def test_refresh_saves_new_eta():
    result, save = refresh_with(
        sample_trip(),
        sample_route(),
    )

    assert result["eta_status"] == "en_route"
    assert result["eta_updated_at"] == NOW
    assert result["eta_at"] == NOW + timedelta(minutes=10)
    save.assert_awaited_once()


def test_refresh_records_arrival_time():
    result, save = refresh_with(
        sample_trip(),
        sample_route(),
        sample_position(GPSStatus.FINISHED),
    )

    assert result["eta_status"] == "arrived"
    assert result["arrived_at"] == NOW
    save.assert_awaited_once()


@pytest.mark.parametrize(
    "trip",
    [
        None,
        sample_trip(status=TripStatus.COMPLETED),
        sample_trip(status=TripStatus.CANCELLED),
        sample_trip(eta_started_at=None),
        sample_trip(planned_arrival_at=None),
        sample_trip(eta_route_calculated_at=None),
        sample_trip(eta_status="arrived"),
    ],
)
def test_refresh_skips_trips_without_active_eta(trip):
    result, save = refresh_with(trip, sample_route())

    assert result is None
    save.assert_not_awaited()


def test_refresh_skips_when_route_missing():
    result, save = refresh_with(sample_trip(), None)

    assert result is None
    save.assert_not_awaited()


def test_refresh_skips_when_route_changed():
    result, save = refresh_with(
        sample_trip(),
        sample_route(
            calculated_at=ROUTE_VERSION + timedelta(minutes=1)
        ),
    )

    assert result is None
    save.assert_not_awaited()


def test_refresh_skips_broken_geometry():
    result, save = refresh_with(
        sample_trip(),
        sample_route(geometry={"type": "Point"}),
    )

    assert result is None
    save.assert_not_awaited()


def test_refresh_all_continues_after_one_failure():
    async def run():
        first = sample_position()
        second = sample_position()

        query = MagicMock()
        query.to_list = AsyncMock(return_value=[first, second])

        with (
            patch(
                f"{SERVICE}.PositionUpdate.find",
                return_value=query,
            ) as find,
            patch(
                f"{SERVICE}.refresh_trip_eta",
                new_callable=AsyncMock,
                side_effect=[RuntimeError("boom"), None],
            ) as refresh,
        ):
            await refresh_trip_etas(NOW)

        statuses = find.call_args.args[0]["status"]["$in"]

        assert statuses == ["running", "paused", "finished"]
        assert refresh.await_count == 2

    asyncio.run(run())


# ---------------------------------------------------
# F14 hooks
# ---------------------------------------------------

def gps_start(existing_position):
    async def run():
        trip = sample_trip()
        route = sample_route(calculated_at=ROUTE_VERSION)

        with (
            patch(
                "app.services.simulated_gps_service."
                "get_trip_context",
                new_callable=AsyncMock,
                return_value=(trip, route),
            ),
            patch(
                "app.services.simulated_gps_service."
                "PositionUpdate",
                MagicMock(
                    trip_id=ObjectId(TRIP_ID),
                    find_one=AsyncMock(
                        return_value=existing_position
                    ),
                ),
            ),
            patch(
                f"{SERVICE}.begin_trip_eta",
                new_callable=AsyncMock,
            ) as begin,
        ):
            await gps.start_simulation(
                TRIP_ID,
                SimpleNamespace(role=Role.DISPATCHER),
                30,
            )

        return begin

    return asyncio.run(run())


def gps_position(status, progress_m):
    position = SimpleNamespace(
        trip_id=ObjectId(TRIP_ID),
        latitude=23.8,
        longitude=90.3,
        status=status,
        progress_m=progress_m,
        speed_kmh=30,
        tick_count=0 if progress_m == 0 else 10,
        route_calculated_at=ROUTE_VERSION,
        updated_at=NOW,
        save=AsyncMock(),
    )

    return position


def test_start_from_beginning_sets_planned_arrival():
    begin = gps_start(gps_position(GPSStatus.IDLE, 0))

    begin.assert_awaited_once()


def test_restart_after_finish_sets_new_plan():
    begin = gps_start(
        gps_position(GPSStatus.FINISHED, 2000)
    )

    begin.assert_awaited_once()


def test_resume_after_pause_keeps_plan():
    begin = gps_start(
        gps_position(GPSStatus.PAUSED, 500)
    )

    begin.assert_not_awaited()


def test_reset_clears_eta():
    async def run():
        trip = sample_trip()

        with (
            patch(
                "app.services.simulated_gps_service."
                "get_trip_context",
                new_callable=AsyncMock,
                return_value=(trip, sample_route()),
            ),
            patch(
                "app.services.simulated_gps_service."
                "PositionUpdate",
                MagicMock(
                    trip_id=ObjectId(TRIP_ID),
                    find_one=AsyncMock(
                        return_value=gps_position(
                            GPSStatus.PAUSED, 500
                        )
                    ),
                ),
            ),
            patch(
                f"{SERVICE}.clear_trip_eta",
                new_callable=AsyncMock,
            ) as clear,
        ):
            await gps.reset_simulation(
                TRIP_ID,
                SimpleNamespace(role=Role.DISPATCHER),
            )

        clear.assert_awaited_once_with(trip)

    asyncio.run(run())


# ---------------------------------------------------
# Reading ETA
# ---------------------------------------------------

def test_trip_response_includes_threshold_and_names():
    response = trip_eta_to_response(
        sample_trip(is_delayed=True, eta_delay_minutes=12.5),
        SimpleNamespace(registration_number="DHA-1234"),
        SimpleNamespace(full_name="Rahim"),
    )

    assert response.vehicle_registration == "DHA-1234"
    assert response.driver_name == "Rahim"
    assert response.is_delayed is True
    assert response.eta_delay_minutes == 12.5
    assert response.delay_threshold_minutes == 10
    assert response.trip_status == "dispatched"


def test_trip_response_without_names():
    response = trip_eta_to_response(sample_trip())

    assert response.vehicle_registration == "Unknown vehicle"
    assert response.driver_name == "Unknown driver"


def test_invalid_trip_id_not_found():
    async def run():
        with pytest.raises(EtaNotFoundError):
            await get_trip_eta(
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
            with pytest.raises(EtaNotFoundError):
                await get_trip_eta(
                    TRIP_ID,
                    SimpleNamespace(role=Role.DISPATCHER),
                )

    asyncio.run(run())


def test_other_driver_cannot_read_trip_eta():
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
            with pytest.raises(EtaForbiddenError):
                await get_trip_eta(
                    TRIP_ID,
                    SimpleNamespace(role=Role.DRIVER),
                )

    asyncio.run(run())


def test_assigned_driver_can_read_trip_eta():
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
                f"{SERVICE}.Vehicle.get",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch(
                f"{SERVICE}.Driver.get",
                new_callable=AsyncMock,
                return_value=None,
            ),
        ):
            response = await get_trip_eta(
                TRIP_ID,
                SimpleNamespace(role=Role.DRIVER),
            )

        assert response.trip_id == TRIP_ID

    asyncio.run(run())


def test_driver_without_profile_sees_no_trips():
    async def run():
        with patch(
            f"{SERVICE}.driver_for_user",
            new_callable=AsyncMock,
            return_value=None,
        ):
            result = await list_trip_etas(
                SimpleNamespace(role=Role.DRIVER),
            )

        assert result.items == []
        assert result.total == 0

    asyncio.run(run())


def test_customer_order_eta_uses_trip_values():
    order = SimpleNamespace(
        id=ObjectId(ORDER_ID),
        reference_code="FP-ABC123",
        delivery_address="House 1, Dhaka",
        status=OrderStatus.OUT_FOR_DELIVERY,
        delivered_at=None,
    )

    response = order_eta_to_response(
        order,
        sample_trip(
            eta_at=NOW,
            is_delayed=True,
            eta_delay_minutes=14,
        ),
    )

    assert response.reference_code == "FP-ABC123"
    assert response.order_status == "out_for_delivery"
    assert response.eta_at == NOW
    assert response.is_delayed is True
    assert not hasattr(response, "driver_name")


def test_customer_order_without_trip():
    order = SimpleNamespace(
        id=ObjectId(ORDER_ID),
        reference_code="FP-ABC123",
        delivery_address="House 1, Dhaka",
        status=OrderStatus.WAREHOUSE,
        delivered_at=None,
    )

    response = order_eta_to_response(order, None)

    assert response.eta_status == "not_started"
    assert response.trip_status is None
    assert response.is_delayed is False


# ---------------------------------------------------
# API access (SRS: Dispatcher, Driver, Customer)
# ---------------------------------------------------

def trip_response():
    return trip_eta_to_response(sample_trip())


@pytest.mark.parametrize(
    "role",
    [Role.DISPATCHER, Role.DRIVER],
)
def test_staff_can_list_trip_etas(role):
    async def run():
        with patch(
            "app.controllers.eta_prediction_controller."
            "list_trip_etas",
            new_callable=AsyncMock,
        ) as mocked:
            mocked.return_value = eta.EtaTripListResponse(
                items=[trip_response()],
                total=1,
                page=1,
                page_size=100,
            )

            response = await call_api(
                make_app(role),
                "/api/v1/eta/trips",
            )

        assert response.status_code == 200
        assert response.json()["total"] == 1

    asyncio.run(run())


@pytest.mark.parametrize(
    "role",
    [Role.ADMIN, Role.CUSTOMER],
)
def test_other_roles_cannot_list_trip_etas(role):
    async def run():
        response = await call_api(
            make_app(role),
            "/api/v1/eta/trips",
        )

        assert response.status_code == 403

    asyncio.run(run())


def test_dispatcher_can_read_one_trip_eta():
    async def run():
        with patch(
            "app.controllers.eta_prediction_controller."
            "get_trip_eta",
            new_callable=AsyncMock,
            return_value=trip_response(),
        ):
            response = await call_api(
                make_app(Role.DISPATCHER),
                f"/api/v1/eta/trips/{TRIP_ID}",
            )

        assert response.status_code == 200
        assert response.json()["trip_id"] == TRIP_ID
        assert response.json()["delay_threshold_minutes"] == 10

    asyncio.run(run())


@pytest.mark.parametrize(
    "error, code",
    [
        (EtaNotFoundError("Trip not found."), 404),
        (EtaForbiddenError("Not yours."), 403),
    ],
)
def test_trip_eta_errors_map_to_http(error, code):
    async def run():
        with patch(
            "app.controllers.eta_prediction_controller."
            "get_trip_eta",
            new_callable=AsyncMock,
            side_effect=error,
        ):
            response = await call_api(
                make_app(Role.DRIVER),
                f"/api/v1/eta/trips/{TRIP_ID}",
            )

        assert response.status_code == code
        assert response.json()["detail"] == str(error)

    asyncio.run(run())


def test_customer_can_list_own_order_etas():
    async def run():
        with patch(
            "app.controllers.eta_prediction_controller."
            "list_customer_order_etas",
            new_callable=AsyncMock,
        ) as mocked:
            mocked.return_value = (
                eta.CustomerOrderEtaListResponse(
                    items=[],
                    total=0,
                )
            )

            response = await call_api(
                make_app(Role.CUSTOMER),
                "/api/v1/eta/my-orders",
            )

        assert response.status_code == 200
        mocked.assert_awaited_once()

    asyncio.run(run())


@pytest.mark.parametrize(
    "role",
    [Role.ADMIN, Role.DISPATCHER, Role.DRIVER],
)
def test_only_customers_use_my_orders(role):
    async def run():
        response = await call_api(
            make_app(role),
            "/api/v1/eta/my-orders",
        )

        assert response.status_code == 403

    asyncio.run(run())


def test_unauthenticated_user_rejected():
    async def run():
        response = await call_api(
            make_app(),
            "/api/v1/eta/trips",
        )

        assert response.status_code == 401

    asyncio.run(run())


def test_customer_sees_only_own_orders_on_trips():
    async def run():
        order = SimpleNamespace(
            id=ObjectId(ORDER_ID),
            reference_code="FP-ABC123",
            delivery_address="House 1, Dhaka",
            status=OrderStatus.OUT_FOR_DELIVERY,
            delivered_at=None,
            trip_id=ObjectId(TRIP_ID),
        )

        query = MagicMock()
        query.sort.return_value = query
        query.limit.return_value = query
        query.to_list = AsyncMock(return_value=[order])

        with (
            patch(
                f"{SERVICE}.Order.find",
                return_value=query,
            ) as find,
            patch(
                f"{SERVICE}.Trip.get",
                new_callable=AsyncMock,
                return_value=sample_trip(eta_at=NOW),
            ),
        ):
            result = await eta.list_customer_order_etas(
                SimpleNamespace(
                    id=ObjectId(USER_ID),
                    role=Role.CUSTOMER,
                )
            )

        filters = find.call_args.args[0]

        assert filters["customer_id"] == ObjectId(USER_ID)
        assert filters["trip_id"] == {"$ne": None}
        assert result.total == 1
        assert result.items[0].eta_at == NOW

    asyncio.run(run())