import asyncio

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bson import ObjectId

import pytest

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.controllers.capacity_check_controller import (
    router as capacity_router,
)
from app.core.access_control import (
    get_current_user,
    require_csrf,
)
from app.models.order import OrderStatus
from app.models.user import Role
from app.models.vehicle import VehicleStatus

from app.schemas.capacity_check_schemas import (
    CapacityCheckRequest,
    CapacityCheckStatus,
)

from app.services import capacity_check_service as service
from app.services.capacity_check_service import (
    VOLUME_EXCEEDED_MESSAGE,
    VOLUME_NOT_CONFIGURED_MESSAGE,
    WEIGHT_EXCEEDED_MESSAGE,
    CapacityCheckError,
    CapacityNotFoundError,
    build_capacity_response,
    ensure_load_fits,
    evaluate_load,
    sum_order_load,
)
from app.services.dispatch_planning_service import (
    DispatchValidationError,
    calculate_dispatch_load,
)


URL = "/api/v1/capacity-checks"
VEHICLE_ID = "507f1f77bcf86cd799439021"
ORDER_1 = "507f1f77bcf86cd799439022"
ORDER_2 = "507f1f77bcf86cd799439023"
TRIP_ID = "507f1f77bcf86cd799439024"
USER_ID = "507f1f77bcf86cd799439025"


def fake_order(
    order_id=ORDER_1,
    weight=100,
    volume=1,
    reference="FP-TEST-001",
):
    # A 1 m x 1 m x volume m box, so F11's
    # dimension check also accepts it.
    return SimpleNamespace(
        id=ObjectId(order_id),
        reference_code=reference,
        weight_kg=weight,
        volume_m3=volume,
        length_cm=100,
        width_cm=100,
        height_cm=volume * 100,
        status=OrderStatus.WAREHOUSE,
        trip_id=None,
    )


def fake_vehicle(capacity_kg=1000, volume_capacity_m3=10):
    return SimpleNamespace(
        id=ObjectId(VEHICLE_ID),
        registration_number="FP-DEMO-001",
        vehicle_type="Truck",
        status=VehicleStatus.AVAILABLE,
        capacity_kg=capacity_kg,
        volume_capacity_m3=volume_capacity_m3,
    )


def two_orders(weight_each=300, volume_each=2):
    return [
        fake_order(ORDER_1, weight_each, volume_each, "FP-TEST-001"),
        fake_order(ORDER_2, weight_each, volume_each, "FP-TEST-002"),
    ]


def request_data(**overrides):
    return {
        "vehicle_id": VEHICLE_ID,
        "order_ids": [ORDER_1, ORDER_2],
        **overrides,
    }


def fake_user(role=Role.DISPATCHER):
    return SimpleNamespace(id=ObjectId(USER_ID), role=role)


def make_app(role=None, bypass_csrf=True):
    app = FastAPI()
    app.include_router(capacity_router, prefix="/api/v1")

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


# Adding up the load

def test_sum_uses_exact_decimals():
    orders = [
        fake_order(ORDER_1, weight=0.1, volume=0.1),
        fake_order(ORDER_2, weight=0.2, volume=0.2),
    ]

    weight, volume = sum_order_load(orders)

    assert weight == Decimal("0.3")
    assert volume == Decimal("0.3")


def test_load_within_limits_is_accepted():
    result = evaluate_load(two_orders(), fake_vehicle())

    assert result["accepted"] is True
    assert result["reasons"] == []
    assert result["total_weight_kg"] == 600
    assert result["total_volume_m3"] == 4
    assert result["remaining_weight_kg"] == 400
    assert result["remaining_volume_m3"] == 6
    assert result["weight_used_percent"] == 60.0
    assert result["volume_used_percent"] == 40.0


def test_load_exactly_at_limit_is_accepted():
    result = evaluate_load(
        two_orders(weight_each=500, volume_each=5),
        fake_vehicle(),
    )

    assert result["accepted"] is True
    assert result["remaining_weight_kg"] == 0
    assert result["weight_used_percent"] == 100.0


def test_weight_overrun_is_rejected():
    result = evaluate_load(
        two_orders(weight_each=600),
        fake_vehicle(),
    )

    assert result["accepted"] is False
    assert result["weight_within_limit"] is False
    assert result["volume_within_limit"] is True
    assert result["reasons"] == [WEIGHT_EXCEEDED_MESSAGE]
    assert result["remaining_weight_kg"] == -200


def test_volume_overrun_is_rejected():
    result = evaluate_load(
        two_orders(volume_each=6),
        fake_vehicle(),
    )

    assert result["accepted"] is False
    assert result["weight_within_limit"] is True
    assert result["volume_within_limit"] is False
    assert result["reasons"] == [VOLUME_EXCEEDED_MESSAGE]


def test_both_overruns_are_reported():
    result = evaluate_load(
        two_orders(weight_each=600, volume_each=6),
        fake_vehicle(),
    )

    assert result["reasons"] == [
        WEIGHT_EXCEEDED_MESSAGE,
        VOLUME_EXCEEDED_MESSAGE,
    ]


def test_missing_volume_capacity_is_rejected():
    result = evaluate_load(
        two_orders(),
        fake_vehicle(volume_capacity_m3=None),
    )

    assert result["accepted"] is False
    assert result["reasons"] == [VOLUME_NOT_CONFIGURED_MESSAGE]
    assert result["volume_capacity_m3"] is None
    assert result["remaining_volume_m3"] is None
    assert result["volume_used_percent"] is None


def test_ensure_load_fits_returns_totals():
    assert ensure_load_fits(
        two_orders(),
        fake_vehicle(),
    ) == (600, 4)


def test_ensure_load_fits_raises_first_reason():
    with pytest.raises(
        CapacityCheckError,
        match="weight",
    ):
        ensure_load_fits(
            two_orders(weight_each=600, volume_each=6),
            fake_vehicle(),
        )


# F7 and F11 must always agree

@pytest.mark.parametrize(
    "weight_each, volume_each, volume_capacity",
    [
        (300, 2, 10),
        (500, 5, 10),
        (500.001, 1, 10),
        (100, 5.000001, 10),
        (600, 6, 10),
        (100, 1, None),
    ],
)
def test_dispatch_matches_capacity_check(
    weight_each,
    volume_each,
    volume_capacity,
):
    orders = two_orders(weight_each, volume_each)
    vehicle = fake_vehicle(volume_capacity_m3=volume_capacity)

    result = evaluate_load(orders, vehicle)

    if result["accepted"]:
        assert calculate_dispatch_load(orders, vehicle) == (
            result["total_weight_kg"],
            result["total_volume_m3"],
        )
    else:
        with pytest.raises(DispatchValidationError) as error:
            calculate_dispatch_load(orders, vehicle)

        assert str(error.value) == result["reasons"][0]


# Response building

def test_response_for_accepted_load():
    response = build_capacity_response(
        two_orders(),
        fake_vehicle(),
    )

    assert response.status == CapacityCheckStatus.ACCEPTED
    assert response.accepted is True
    assert response.order_count == 2
    assert response.orders[1].reference_code == "FP-TEST-002"
    assert response.vehicle_registration == "FP-DEMO-001"
    assert response.trip_id is None


def test_response_for_rejected_load():
    response = build_capacity_response(
        two_orders(weight_each=600),
        fake_vehicle(),
        trip_id=TRIP_ID,
    )

    assert response.status == CapacityCheckStatus.REJECTED
    assert response.accepted is False
    assert response.trip_id == TRIP_ID


# Schema validation

def test_request_accepts_valid_data():
    data = CapacityCheckRequest(**request_data())
    assert data.order_ids == [ORDER_1, ORDER_2]


@pytest.mark.parametrize(
    "overrides",
    [
        {"vehicle_id": "bad-id"},
        {"order_ids": []},
        {"order_ids": ["bad-id"]},
        {"order_ids": [ORDER_1, ORDER_1]},
        {"order_ids": [str(ObjectId()) for _ in range(21)]},
        {"extra_field": True},
    ],
)
def test_request_rejects_invalid_data(overrides):
    with pytest.raises(ValidationError):
        CapacityCheckRequest(**request_data(**overrides))


# Service with mocked database

def test_check_load_success():
    orders = {str(order.id): order for order in two_orders()}

    async def get_order(order_id):
        return orders.get(str(order_id))

    with (
        patch.object(
            service.Vehicle,
            "get",
            AsyncMock(return_value=fake_vehicle()),
        ),
        patch.object(
            service.Order,
            "get",
            AsyncMock(side_effect=get_order),
        ),
    ):
        response = asyncio.run(
            service.check_load(
                CapacityCheckRequest(**request_data())
            )
        )

    assert response.accepted is True
    assert response.total_weight_kg == 600


def test_check_load_missing_vehicle():
    with patch.object(
        service.Vehicle,
        "get",
        AsyncMock(return_value=None),
    ):
        with pytest.raises(
            CapacityNotFoundError,
            match="Vehicle",
        ):
            asyncio.run(
                service.check_load(
                    CapacityCheckRequest(**request_data())
                )
            )


def test_check_load_missing_order():
    with (
        patch.object(
            service.Vehicle,
            "get",
            AsyncMock(return_value=fake_vehicle()),
        ),
        patch.object(
            service.Order,
            "get",
            AsyncMock(return_value=None),
        ),
    ):
        with pytest.raises(
            CapacityNotFoundError,
            match="order",
        ):
            asyncio.run(
                service.check_load(
                    CapacityCheckRequest(**request_data())
                )
            )


def test_check_trip_load_success():
    trip = SimpleNamespace(
        id=ObjectId(TRIP_ID),
        vehicle_id=ObjectId(VEHICLE_ID),
        order_ids=[ObjectId(ORDER_1), ObjectId(ORDER_2)],
    )
    orders = {str(order.id): order for order in two_orders()}

    async def get_order(order_id):
        return orders.get(str(order_id))

    with (
        patch.object(
            service.Trip,
            "get",
            AsyncMock(return_value=trip),
        ),
        patch.object(
            service.Vehicle,
            "get",
            AsyncMock(return_value=fake_vehicle()),
        ),
        patch.object(
            service.Order,
            "get",
            AsyncMock(side_effect=get_order),
        ),
    ):
        response = asyncio.run(service.check_trip_load(TRIP_ID))

    assert response.trip_id == TRIP_ID
    assert response.order_count == 2
    assert response.accepted is True


def test_check_trip_load_invalid_id():
    with pytest.raises(CapacityNotFoundError, match="Trip"):
        asyncio.run(service.check_trip_load("bad-id"))


def test_check_trip_load_missing_trip():
    with patch.object(
        service.Trip,
        "get",
        AsyncMock(return_value=None),
    ):
        with pytest.raises(CapacityNotFoundError, match="Trip"):
            asyncio.run(service.check_trip_load(TRIP_ID))


# Controller and permissions

def test_dispatcher_gets_accepted_result():
    with patch(
        "app.controllers.capacity_check_controller.check_load",
        AsyncMock(
            return_value=build_capacity_response(
                two_orders(),
                fake_vehicle(),
            )
        ),
    ):
        response = asyncio.run(
            send(
                make_app(Role.DISPATCHER),
                "POST",
                URL,
                json=request_data(),
            )
        )

    assert response.status_code == 200
    assert response.json()["status"] == "accepted"
    assert response.json()["total_weight_kg"] == 600


def test_rejected_load_is_reported_with_reasons():
    with patch(
        "app.controllers.capacity_check_controller.check_load",
        AsyncMock(
            return_value=build_capacity_response(
                two_orders(weight_each=600),
                fake_vehicle(),
            )
        ),
    ):
        response = asyncio.run(
            send(
                make_app(Role.DISPATCHER),
                "POST",
                URL,
                json=request_data(),
            )
        )

    body = response.json()

    assert response.status_code == 200
    assert body["status"] == "rejected"
    assert body["accepted"] is False
    assert body["reasons"] == [WEIGHT_EXCEEDED_MESSAGE]


def test_missing_records_return_404():
    with patch(
        "app.controllers.capacity_check_controller.check_load",
        AsyncMock(side_effect=CapacityNotFoundError("x")),
    ):
        response = asyncio.run(
            send(
                make_app(Role.DISPATCHER),
                "POST",
                URL,
                json=request_data(),
            )
        )

    assert response.status_code == 404


def test_invalid_body_returns_422():
    response = asyncio.run(
        send(
            make_app(Role.DISPATCHER),
            "POST",
            URL,
            json=request_data(order_ids=[]),
        )
    )

    assert response.status_code == 422


def test_trip_check_endpoint():
    with patch(
        "app.controllers.capacity_check_controller"
        ".check_trip_load",
        AsyncMock(
            return_value=build_capacity_response(
                two_orders(),
                fake_vehicle(),
                trip_id=TRIP_ID,
            )
        ),
    ):
        response = asyncio.run(
            send(
                make_app(Role.DISPATCHER),
                "GET",
                f"{URL}/trips/{TRIP_ID}",
            )
        )

    assert response.status_code == 200
    assert response.json()["trip_id"] == TRIP_ID


def test_trip_check_not_found():
    with patch(
        "app.controllers.capacity_check_controller"
        ".check_trip_load",
        AsyncMock(side_effect=CapacityNotFoundError("x")),
    ):
        response = asyncio.run(
            send(
                make_app(Role.DISPATCHER),
                "GET",
                f"{URL}/trips/{TRIP_ID}",
            )
        )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "role",
    [Role.ADMIN, Role.DRIVER, Role.CUSTOMER],
)
def test_only_dispatcher_can_check(role):
    app = make_app(role)

    for method, url in (
        ("POST", URL),
        ("GET", f"{URL}/trips/{TRIP_ID}"),
    ):
        response = asyncio.run(
            send(app, method, url, json=request_data())
        )
        assert response.status_code == 403


def test_unauthenticated_rejected():
    response = asyncio.run(
        send(make_app(), "POST", URL, json=request_data())
    )

    assert response.status_code == 401


def test_check_requires_csrf():
    response = asyncio.run(
        send(
            make_app(Role.DISPATCHER, bypass_csrf=False),
            "POST",
            URL,
            json=request_data(),
        )
    )

    assert response.status_code == 403