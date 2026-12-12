import asyncio

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bson import ObjectId

import pytest

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.controllers.fuel_and_mileage_log_controller import (
    router as fuel_router,
)
from app.core.access_control import (
    get_current_user,
    require_csrf,
)
from app.models.fuel_log import (
    FUEL_COST_CURRENCY,
    FUEL_EFFICIENCY_LIMITS_KM_PER_L,
    FuelLog,
    calculate_efficiency,
    calculate_fuel_cost,
    evaluate_consumption,
    get_efficiency_limits,
)
from app.models.trip import TripStatus
from app.models.user import Role

from app.schemas.fuel_and_mileage_log_schemas import (
    FuelLogCreate,
    FuelLogListResponse,
)

from app.services import fuel_and_mileage_log_service as service
from app.services.fuel_and_mileage_log_service import (
    FuelLogConflictError,
    FuelLogForbiddenError,
    FuelLogNotFoundError,
    FuelLogValidationError,
    build_fuel_log_values,
    fuel_log_to_response,
    get_fuel_limits,
    summarize_fuel_logs,
)


URL = "/api/v1/fuel-logs"
TRIP_ID = "507f1f77bcf86cd799439011"
VEHICLE_ID = "507f1f77bcf86cd799439012"
DRIVER_ID = "507f1f77bcf86cd799439013"
USER_ID = "507f1f77bcf86cd799439014"
LOG_ID = "507f1f77bcf86cd799439015"


def create_data(**overrides):
    return {
        "trip_id": TRIP_ID,
        "distance_km": 100,
        "fuel_litres": 20,
        "fuel_price_per_litre": 120,
        **overrides,
    }


def fake_trip(
    status=TripStatus.COMPLETED,
    actual_distance=None,
    driver_id=DRIVER_ID,
):
    return SimpleNamespace(
        id=ObjectId(TRIP_ID),
        vehicle_id=ObjectId(VEHICLE_ID),
        driver_id=ObjectId(driver_id),
        status=status,
        actual_distance_km=actual_distance,
        estimated_distance_km=95.0,
        completed_at=datetime.now(timezone.utc),
        save=AsyncMock(),
    )


def fake_vehicle(vehicle_type="Truck"):
    return SimpleNamespace(
        id=ObjectId(VEHICLE_ID),
        registration_number="FP-DEMO-001",
        vehicle_type=vehicle_type,
    )


def fake_driver(driver_id=DRIVER_ID):
    return SimpleNamespace(
        id=ObjectId(driver_id),
        full_name="Test Driver",
    )


def fake_user(role=Role.DISPATCHER):
    return SimpleNamespace(id=ObjectId(USER_ID), role=role)


def sample_log(**overrides):
    values = build_fuel_log_values(
        fake_trip(),
        fake_vehicle(),
        fake_driver(),
        FuelLogCreate(**create_data()),
        ObjectId(USER_ID),
    )
    values.update(overrides)

    return SimpleNamespace(
        id=ObjectId(LOG_ID),
        created_at=datetime.now(timezone.utc),
        **values,
    )


def make_app(role=None, bypass_csrf=True):
    app = FastAPI()
    app.include_router(fuel_router, prefix="/api/v1")

    if role is not None:
        app.dependency_overrides[get_current_user] = (
            lambda: fake_user(role)
        )

    if bypass_csrf:
        app.dependency_overrides[require_csrf] = lambda: None

    return app


async def send(app, method, url, **kwargs):
    transport = ASGITransport(app=app)

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        return await client.request(method, url, **kwargs)


# Agreed defaults and calculations

def test_agreed_defaults_for_f20():
    assert FUEL_COST_CURRENCY == "BDT"
    assert FUEL_EFFICIENCY_LIMITS_KM_PER_L == {
        "mini van": (8.0, 14.0),
        "van": (6.0, 11.0),
        "truck": (3.0, 7.0),
    }


def test_limits_match_vehicle_type_names():
    assert get_efficiency_limits("Mini Van") == (8.0, 14.0)
    assert get_efficiency_limits("  mini   VAN ") == (8.0, 14.0)
    assert get_efficiency_limits("Truck") == (3.0, 7.0)
    assert get_efficiency_limits("Bus") is None
    assert get_efficiency_limits(None) is None


def test_efficiency_and_cost():
    assert calculate_efficiency(100, 20) == 5.0
    assert calculate_efficiency(100, 3) == 33.33
    assert calculate_fuel_cost(20, 120) == 2400.0
    assert calculate_fuel_cost(12.5, 119.99) == 1499.88


def test_efficiency_never_divides_by_zero():
    assert calculate_efficiency(100, 0) == 0.0
    assert calculate_efficiency(100, None) == 0.0


def test_normal_consumption_not_flagged():
    unusual, note, low, high = evaluate_consumption("Truck", 5)

    assert unusual is False
    assert (low, high) == (3.0, 7.0)
    assert "normal" in note


def test_limits_are_inclusive():
    assert evaluate_consumption("Van", 6.0)[0] is False
    assert evaluate_consumption("Van", 11.0)[0] is False


def test_high_fuel_use_flagged():
    unusual, note, _, _ = evaluate_consumption("Truck", 2.5)

    assert unusual is True
    assert "higher" in note


def test_suspiciously_low_fuel_use_flagged():
    unusual, note, _, _ = evaluate_consumption("Mini Van", 20)

    assert unusual is True
    assert "lower" in note


def test_unknown_vehicle_type_not_flagged():
    unusual, _, low, high = evaluate_consumption("Bus", 1)

    assert unusual is False
    assert low is None and high is None


# Schema validation

def test_invalid_fuel_input_rejected():
    bad_values = [
        {"fuel_litres": 0},
        {"fuel_litres": -5},
        {"fuel_litres": 1001},
        {"fuel_price_per_litre": 0},
        {"distance_km": 0},
        {"distance_km": -10},
        {"distance_km": float("inf")},
        {"trip_id": "short"},
        {"fuel_cost": 50},
    ]

    for override in bad_values:
        with pytest.raises(ValidationError):
            FuelLogCreate(**create_data(**override))


def test_distance_is_optional_and_notes_cleaned():
    data = FuelLogCreate(
        **create_data(distance_km=None, notes="   ")
    )

    assert data.distance_km is None
    assert data.notes is None


# Building a log

def test_build_values_snapshots_trip_details():
    values = build_fuel_log_values(
        fake_trip(),
        fake_vehicle("Truck"),
        fake_driver(),
        FuelLogCreate(**create_data()),
        ObjectId(USER_ID),
    )

    assert values["distance_km"] == 100
    assert values["efficiency_km_per_l"] == 5.0
    assert values["fuel_cost"] == 2400.0
    assert values["currency"] == "BDT"
    assert values["is_unusual"] is False
    assert values["vehicle_registration"] == "FP-DEMO-001"
    assert values["driver_name"] == "Test Driver"
    assert values["trip_completed_at"] is not None

    log = FuelLog.model_construct(**values)
    assert log.distance_km == 100


def test_build_values_uses_trip_actual_distance():
    values = build_fuel_log_values(
        fake_trip(actual_distance=60),
        fake_vehicle("Truck"),
        fake_driver(),
        FuelLogCreate(**create_data(distance_km=None)),
        ObjectId(USER_ID),
    )

    assert values["distance_km"] == 60
    assert values["efficiency_km_per_l"] == 3.0


def test_build_values_requires_some_distance():
    with pytest.raises(FuelLogValidationError):
        build_fuel_log_values(
            fake_trip(actual_distance=None),
            fake_vehicle(),
            fake_driver(),
            FuelLogCreate(**create_data(distance_km=None)),
            ObjectId(USER_ID),
        )


def test_build_values_flags_unusual():
    values = build_fuel_log_values(
        fake_trip(),
        fake_vehicle("Truck"),
        fake_driver(),
        FuelLogCreate(**create_data(fuel_litres=50)),
        ObjectId(USER_ID),
    )

    assert values["efficiency_km_per_l"] == 2.0
    assert values["is_unusual"] is True


def test_summary_for_f20():
    logs = [
        sample_log(),
        sample_log(
            distance_km=50,
            fuel_litres=25,
            fuel_cost=3000.0,
            is_unusual=True,
        ),
    ]

    summary = summarize_fuel_logs(logs)

    assert summary.log_count == 2
    assert summary.total_distance_km == 150
    assert summary.total_fuel_litres == 45
    assert summary.total_fuel_cost == 5400.0
    assert summary.average_efficiency_km_per_l == 3.33
    assert summary.unusual_count == 1
    assert summary.currency == "BDT"


def test_empty_summary():
    summary = summarize_fuel_logs([])

    assert summary.log_count == 0
    assert summary.average_efficiency_km_per_l == 0.0


def test_limits_response():
    limits = get_fuel_limits()

    assert limits.currency == "BDT"
    assert {item.vehicle_type for item in limits.limits} == {
        "Mini Van",
        "Van",
        "Truck",
    }


# Create service with mocked database

def make_fake_fuel_log(existing=None, insert_error=None):
    class FakeFuelLog:
        find_one = AsyncMock(return_value=existing)
        created = []

        def __init__(self, **values):
            self.__dict__.update(values)
            self.id = ObjectId(LOG_ID)
            self.created_at = datetime.now(timezone.utc)
            FakeFuelLog.created.append(self)

        async def insert(self):
            if insert_error:
                raise insert_error

    return FakeFuelLog


def run_create(
    trip,
    user,
    existing=None,
    driver_for_user=None,
    vehicle=None,
):
    fake_log_class = make_fake_fuel_log(existing)
    add_distance = AsyncMock()

    async def run():
        with (
            patch.object(
                service,
                "get_trip_document",
                AsyncMock(return_value=trip),
            ),
            patch.object(
                service,
                "driver_for_user",
                AsyncMock(return_value=driver_for_user),
            ),
            patch.object(service, "FuelLog", fake_log_class),
            patch.object(
                service.Vehicle,
                "get",
                AsyncMock(return_value=vehicle or fake_vehicle()),
                create=True,
            ),
            patch.object(
                service.Driver,
                "get",
                AsyncMock(return_value=fake_driver()),
                create=True,
            ),
            patch.object(
                service,
                "add_vehicle_distance",
                add_distance,
            ),
        ):
            return await service.create_fuel_log(
                FuelLogCreate(**create_data()),
                user,
            )

    return asyncio.run(run()), add_distance, fake_log_class


def test_create_log_updates_odometer_and_trip():
    trip = fake_trip(actual_distance=None)

    result, add_distance, _ = run_create(trip, fake_user())

    assert result.fuel_cost == 2400.0
    assert result.efficiency_km_per_l == 5.0

    assert trip.actual_distance_km == 100
    trip.save.assert_awaited_once()

    add_distance.assert_awaited_once()
    vehicle_id, mileage, actor = add_distance.await_args.args
    assert vehicle_id == VEHICLE_ID
    assert mileage.distance_km == 100
    assert actor == ObjectId(USER_ID)


def test_create_keeps_existing_trip_distance():
    trip = fake_trip(actual_distance=100)

    run_create(trip, fake_user())

    trip.save.assert_not_awaited()


def test_only_completed_trips_can_be_logged():
    for status in (TripStatus.DISPATCHED, TripStatus.CANCELLED):
        with pytest.raises(FuelLogConflictError):
            run_create(fake_trip(status=status), fake_user())


def test_second_log_for_same_trip_rejected():
    with pytest.raises(FuelLogConflictError):
        run_create(
            fake_trip(),
            fake_user(),
            existing=object(),
        )


def test_driver_can_log_own_trip():
    result, _, _ = run_create(
        fake_trip(),
        fake_user(Role.DRIVER),
        driver_for_user=fake_driver(),
    )

    assert result.trip_id == TRIP_ID


def test_driver_cannot_log_other_driver_trip():
    with pytest.raises(FuelLogForbiddenError):
        run_create(
            fake_trip(),
            fake_user(Role.DRIVER),
            driver_for_user=fake_driver(
                "507f1f77bcf86cd799439099"
            ),
        )


def test_unlinked_driver_account_cannot_log():
    with pytest.raises(FuelLogForbiddenError):
        run_create(
            fake_trip(),
            fake_user(Role.DRIVER),
            driver_for_user=None,
        )


def test_invalid_trip_id_not_found():
    with pytest.raises(FuelLogNotFoundError):
        asyncio.run(service.get_trip_document("bad-id"))


def test_driver_visibility_filter():
    async def run(driver):
        with patch.object(
            service,
            "driver_for_user",
            AsyncMock(return_value=driver),
        ):
            return await service.visibility_filter(
                fake_user(Role.DRIVER)
            )

    assert asyncio.run(run(fake_driver())) == {
        "driver_id": ObjectId(DRIVER_ID)
    }
    assert asyncio.run(run(None)) is None

    staff = asyncio.run(
        service.visibility_filter(fake_user(Role.ADMIN))
    )
    assert staff == {}


# Controller and permissions

@pytest.mark.parametrize(
    "role",
    [Role.ADMIN, Role.DISPATCHER, Role.DRIVER],
)
def test_allowed_roles_can_list(role):
    listing = FuelLogListResponse(
        items=[fuel_log_to_response(sample_log())],
        total=1,
        page=1,
        page_size=10,
    )

    with patch(
        "app.controllers.fuel_and_mileage_log_controller"
        ".list_fuel_logs",
        AsyncMock(return_value=listing),
    ):
        response = asyncio.run(
            send(make_app(role), "GET", URL)
        )

    assert response.status_code == 200
    assert response.json()["items"][0]["currency"] == "BDT"


def test_customer_cannot_use_fuel_logs():
    app = make_app(Role.CUSTOMER)

    for method, url in (
        ("GET", URL),
        ("GET", f"{URL}/limits"),
        ("POST", URL),
    ):
        response = asyncio.run(
            send(app, method, url, json=create_data())
        )
        assert response.status_code == 403


def test_unauthenticated_rejected():
    response = asyncio.run(send(make_app(), "GET", URL))
    assert response.status_code == 401


def test_create_returns_201():
    with patch(
        "app.controllers.fuel_and_mileage_log_controller"
        ".create_fuel_log",
        AsyncMock(
            return_value=fuel_log_to_response(sample_log())
        ),
    ):
        response = asyncio.run(
            send(
                make_app(Role.DRIVER),
                "POST",
                URL,
                json=create_data(),
            )
        )

    assert response.status_code == 201
    assert response.json()["fuel_cost"] == 2400.0


@pytest.mark.parametrize(
    "error, code",
    [
        (FuelLogNotFoundError("x"), 404),
        (FuelLogForbiddenError("x"), 403),
        (FuelLogConflictError("x"), 409),
        (FuelLogValidationError("x"), 422),
    ],
)
def test_create_error_mapping(error, code):
    with patch(
        "app.controllers.fuel_and_mileage_log_controller"
        ".create_fuel_log",
        AsyncMock(side_effect=error),
    ):
        response = asyncio.run(
            send(
                make_app(Role.DISPATCHER),
                "POST",
                URL,
                json=create_data(),
            )
        )

    assert response.status_code == code


def test_create_requires_csrf():
    response = asyncio.run(
        send(
            make_app(Role.DISPATCHER, bypass_csrf=False),
            "POST",
            URL,
            json=create_data(),
        )
    )

    assert response.status_code == 403


def test_limits_endpoint():
    response = asyncio.run(
        send(make_app(Role.DRIVER), "GET", f"{URL}/limits")
    )

    assert response.status_code == 200
    assert response.json()["currency"] == "BDT"