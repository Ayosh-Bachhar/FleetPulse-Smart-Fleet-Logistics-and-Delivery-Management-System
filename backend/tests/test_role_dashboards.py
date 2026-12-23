import asyncio
from contextlib import ExitStack, contextmanager
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.access_control import get_current_user
from app.controllers.role_dashboards_controller import router

from app.models.order import OrderStatus
from app.models.trip import TripStatus
from app.models.user import Role
from app.models.vehicle import VehicleStatus

from app.services import fuel_and_mileage_log_service
from app.services import order_lifecycle_service
from app.services import role_dashboards_service as service


# 12:00 UTC = 18:00 in Bangladesh, on 10 January.
NOW = datetime(2030, 1, 10, 12, 0, tzinfo=timezone.utc)

URL = "/api/v1/dashboard"


# ---------------------------------------------------
# A small in-memory database
#
# It applies the real filters of the service, so the
# tests prove which records each role can reach.
# ---------------------------------------------------

def value_matches(value, condition):
    if not isinstance(condition, dict):
        return value == condition

    checks = {
        "$in": lambda: value in condition["$in"],
        "$ne": lambda: value != condition["$ne"],
        "$gte": lambda: (
            value is not None
            and value >= condition["$gte"]
        ),
    }

    return all(checks[name]() for name in condition)


def matches(document, filters):
    return all(
        value_matches(
            getattr(document, "id" if field == "_id" else field),
            condition,
        )
        for field, condition in filters.items()
    )


class FakeQuery:
    def __init__(self, documents):
        self.documents = documents

    def sort(self, *fields):
        for field in reversed(fields):
            self.documents = sorted(
                self.documents,
                key=lambda item: getattr(
                    item, field.lstrip("-")
                ),
                reverse=field.startswith("-"),
            )

        return self

    def limit(self, size):
        self.documents = self.documents[:size]

        return self

    async def count(self):
        return len(self.documents)

    async def to_list(self):
        return list(self.documents)


class FakeModel:
    def __init__(self, documents):
        self.documents = documents

    def find(self, filters):
        return FakeQuery([
            document
            for document in self.documents
            if matches(document, filters)
        ])

    async def find_one(self, filters):
        found = await self.find(filters).to_list()

        return found[0] if found else None

    async def get(self, document_id):
        return await self.find_one({"_id": document_id})


# ---------------------------------------------------
# Sample records
# ---------------------------------------------------

def make_user(role, **changes):
    values = dict(
        id=ObjectId(),
        full_name="Test User",
        role=role,
        is_active=True,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def make_order(customer, status=OrderStatus.PLACED, **changes):
    values = dict(
        id=ObjectId(),
        reference_code=f"FP-{ObjectId()}",
        customer_id=customer.id,
        delivery_address="House 1, Gulshan, Dhaka",
        weight_kg=10.0,
        is_rush=False,
        status=status,
        trip_id=None,
        price=None,
        created_at=NOW - timedelta(days=2),
        delivered_at=None,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def make_vehicle(status=VehicleStatus.AVAILABLE, **changes):
    values = dict(
        id=ObjectId(),
        registration_number="DHA-11-2233",
        capacity_kg=1000.0,
        status=status,
        odometer_km=100.0,
        last_service_km=0.0,
        service_interval_km=5000.0,
        maintenance_due=False,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def make_trip(driver, vehicle, orders=(), **changes):
    values = dict(
        id=ObjectId(),
        driver_id=driver.id,
        vehicle_id=vehicle.id,
        order_ids=[order.id for order in orders],
        status=TripStatus.DISPATCHED,
        start_at=NOW - timedelta(hours=1),
        end_at=NOW + timedelta(hours=5),
        total_weight_kg=250.0,
        eta_status="en_route",
        eta_at=NOW + timedelta(minutes=30),
        eta_delay_minutes=2.0,
        is_delayed=False,
    )
    values.update(changes)

    trip = SimpleNamespace(**values)

    for order in orders:
        order.trip_id = trip.id

    return trip


def make_fuel_log(trip, **changes):
    values = dict(
        id=ObjectId(),
        trip_id=trip.id,
        driver_id=trip.driver_id,
        distance_km=100.0,
        fuel_litres=10.0,
        fuel_cost=1200.0,
        is_unusual=False,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def make_world():
    """
    Two customers and two drivers, so every test can
    check that nobody sees the other one's records.
    """
    admin = make_user(Role.ADMIN)
    dispatcher = make_user(Role.DISPATCHER)
    driver_user = make_user(Role.DRIVER)
    other_driver_user = make_user(Role.DRIVER)
    customer = make_user(Role.CUSTOMER)
    other_customer = make_user(Role.CUSTOMER)
    inactive_customer = make_user(
        Role.CUSTOMER,
        is_active=False,
    )

    driver = SimpleNamespace(
        id=ObjectId(),
        user_id=driver_user.id,
        full_name="Rahim Uddin",
    )
    other_driver = SimpleNamespace(
        id=ObjectId(),
        user_id=other_driver_user.id,
        full_name="Karim Ali",
    )

    van = make_vehicle()
    truck = make_vehicle(registration_number="DHA-22-4455")
    in_service = make_vehicle(
        VehicleStatus.MAINTENANCE,
        registration_number="DHA-33-6677",
        maintenance_due=True,
    )

    # Customer's orders.
    placed = make_order(customer)
    on_road = make_order(
        customer,
        OrderStatus.OUT_FOR_DELIVERY,
        price=SimpleNamespace(total=300.25),
        created_at=NOW - timedelta(hours=8),
    )
    delivered = make_order(
        customer,
        OrderStatus.DELIVERED,
        price=SimpleNamespace(total=199.5),
        delivered_at=NOW - timedelta(hours=1),
    )

    # Other customer's orders.
    other_rush = make_order(
        other_customer,
        OrderStatus.WAREHOUSE,
        is_rush=True,
        price=SimpleNamespace(total=9999.0),
    )
    other_on_road = make_order(
        other_customer,
        OrderStatus.OUT_FOR_DELIVERY,
    )
    other_delivered = make_order(
        other_customer,
        OrderStatus.DELIVERED,
        delivered_at=NOW - timedelta(days=3),
    )

    active = make_trip(driver, van, [on_road])
    other_active = make_trip(
        other_driver,
        truck,
        [other_on_road],
        is_delayed=True,
        eta_delay_minutes=25.0,
    )
    done = make_trip(
        driver,
        van,
        [delivered],
        status=TripStatus.COMPLETED,
        eta_status="arrived",
    )
    other_done = make_trip(
        other_driver,
        truck,
        [other_delivered],
        status=TripStatus.COMPLETED,
        eta_status="arrived",
        is_delayed=True,
    )

    return SimpleNamespace(
        admin=admin,
        dispatcher=dispatcher,
        driver_user=driver_user,
        other_driver_user=other_driver_user,
        customer=customer,
        other_customer=other_customer,
        driver=driver,
        placed=placed,
        on_road=on_road,
        delivered=delivered,
        other_rush=other_rush,
        active=active,
        other_active=other_active,
        done=done,
        users=[
            admin,
            dispatcher,
            driver_user,
            other_driver_user,
            customer,
            other_customer,
            inactive_customer,
        ],
        drivers=[driver, other_driver],
        vehicles=[van, truck, in_service],
        orders=[
            placed,
            on_road,
            delivered,
            other_rush,
            other_on_road,
            other_delivered,
        ],
        trips=[active, other_active, done, other_done],
        fuel_logs=[
            make_fuel_log(
                other_done,
                fuel_cost=5000.0,
                is_unusual=True,
            ),
        ],
    )


@contextmanager
def database(world):
    models = {
        "User": world.users,
        "Driver": world.drivers,
        "Vehicle": world.vehicles,
        "Order": world.orders,
        "Trip": world.trips,
        "FuelLog": world.fuel_logs,
    }

    # F19 reuses F5 and F9 functions, so their models
    # are replaced as well.
    modules = (
        service,
        fuel_and_mileage_log_service,
        order_lifecycle_service,
    )

    with ExitStack() as stack:
        stack.enter_context(
            patch.object(service, "now_utc", lambda: NOW)
        )

        for module in modules:
            for name, documents in models.items():
                if hasattr(module, name):
                    stack.enter_context(patch.object(
                        module,
                        name,
                        FakeModel(documents),
                    ))

        yield


def load(world, user):
    with database(world):
        return asyncio.run(
            service.get_role_dashboard(user)
        )


def as_dict(items):
    return {item.key: item.count for item in items}


# ---------------------------------------------------
# Building blocks
# ---------------------------------------------------

def test_day_starts_at_bangladesh_midnight():
    # Midnight in Dhaka is 18:00 UTC the day before.
    assert service.start_of_day(NOW) == datetime(
        2030, 1, 9, 18, 0, tzinfo=timezone.utc
    )


def test_late_utc_evening_is_already_the_next_day():
    late = datetime(2030, 1, 10, 19, 0, tzinfo=timezone.utc)

    assert service.start_of_day(late) == datetime(
        2030, 1, 10, 18, 0, tzinfo=timezone.utc
    )


def test_as_utc_adds_missing_timezone():
    assert service.as_utc(datetime(2030, 1, 1)) == datetime(
        2030, 1, 1, tzinfo=timezone.utc
    )
    assert service.as_utc(None) is None


def test_count_values_includes_zeros():
    result = service.count_values(
        [OrderStatus.PLACED, OrderStatus.PLACED],
        OrderStatus,
    )

    assert as_dict(result) == {
        "placed": 2,
        "warehouse": 0,
        "out_for_delivery": 0,
        "delivered": 0,
    }


def test_deliveries_per_day_covers_seven_days():
    result = service.deliveries_per_day([], NOW)

    assert len(result) == 7
    assert result[0].day == date(2030, 1, 4)
    assert result[-1].day == date(2030, 1, 10)
    assert all(item.delivered == 0 for item in result)


def test_deliveries_are_counted_on_the_bangladesh_day():
    orders = [
        # 01:00 on 10 January in Dhaka, naive as in MongoDB.
        SimpleNamespace(
            delivered_at=datetime(2030, 1, 9, 19, 0)
        ),
        # 23:00 on 9 January in Dhaka.
        SimpleNamespace(
            delivered_at=datetime(2030, 1, 9, 17, 0)
        ),
    ]

    result = service.deliveries_per_day(orders, NOW)

    assert result[-1].delivered == 1
    assert result[-2].delivered == 1


def test_performance_percent():
    result = service.build_performance(5, 3, 1)

    assert result.completed_trips == 5
    assert result.on_time_trips == 2
    assert result.delayed_trips == 1
    assert result.on_time_percent == 66.7


def test_performance_without_measured_trips():
    result = service.build_performance(2, 0, 0)

    assert result.on_time_percent is None


@pytest.mark.parametrize(
    ("vehicle", "expected"),
    [
        (make_vehicle(), False),
        (make_vehicle(VehicleStatus.MAINTENANCE), True),
        (make_vehicle(maintenance_due=True), True),
        (make_vehicle(odometer_km=5000.0), True),
    ],
)
def test_needs_service_uses_the_f4_rule(vehicle, expected):
    assert service.needs_service(vehicle) is expected


def test_trip_with_deleted_vehicle_and_driver():
    world = make_world()

    result = service.trip_to_dashboard(
        world.active,
        None,
        None,
        0,
    )

    assert result.vehicle_registration == "Unknown vehicle"
    assert result.driver_name == "Unknown driver"
    assert result.weight_used_percent is None


# ---------------------------------------------------
# Admin
# ---------------------------------------------------

def test_admin_sees_company_statistics():
    world = make_world()

    result = load(world, world.admin)

    assert result.role == "admin"
    assert result.total_orders == 6
    assert as_dict(result.orders_by_status) == {
        "placed": 1,
        "warehouse": 1,
        "out_for_delivery": 2,
        "delivered": 2,
    }
    assert result.active_trips == 2
    assert result.delayed_active_trips == 1


def test_admin_user_counts_skip_inactive_accounts():
    world = make_world()

    result = load(world, world.admin)

    assert result.active_users == 6
    assert as_dict(result.users_by_role) == {
        "admin": 1,
        "dispatcher": 1,
        "driver": 2,
        "customer": 2,
    }


def test_admin_deliveries():
    world = make_world()

    result = load(world, world.admin)

    assert result.delivered_today == 1
    assert [
        item.delivered
        for item in result.deliveries_last_7_days
    ] == [0, 0, 0, 1, 0, 0, 1]


def test_admin_vehicles():
    world = make_world()

    result = load(world, world.admin)

    assert result.total_vehicles == 3
    assert as_dict(result.vehicles_by_status) == {
        "available": 2,
        "in_use": 0,
        "maintenance": 1,
        "inactive": 0,
    }
    assert result.vehicles_needing_service == 1


def test_admin_performance_and_fuel():
    world = make_world()

    result = load(world, world.admin)

    assert result.performance.completed_trips == 2
    assert result.performance.on_time_percent == 50.0
    assert result.fuel.log_count == 1
    assert result.fuel.total_fuel_cost == 5000.0


def test_admin_does_not_receive_order_prices():
    # F8 prices are for Customer and Dispatcher only.
    world = make_world()

    result = load(world, world.admin).model_dump()

    assert "total_charges" not in result


def test_empty_company():
    world = make_world()

    for name in (
        "orders",
        "trips",
        "vehicles",
        "fuel_logs",
    ):
        setattr(world, name, [])

    result = load(world, world.admin)

    assert result.total_orders == 0
    assert result.performance.on_time_percent is None
    assert result.fuel.total_fuel_cost == 0


# ---------------------------------------------------
# Dispatcher
# ---------------------------------------------------

def test_dispatcher_order_queue():
    world = make_world()

    result = load(world, world.dispatcher)

    assert result.role == "dispatcher"
    assert result.orders_to_prepare == 1
    assert result.orders_ready_to_dispatch == 1
    assert result.rush_orders_waiting == 1
    assert result.delivered_today == 1


def test_order_on_a_trip_is_not_ready_to_dispatch():
    world = make_world()
    world.other_rush.trip_id = world.active.id

    result = load(world, world.dispatcher)

    assert result.orders_ready_to_dispatch == 0
    assert result.rush_orders_waiting == 0


def test_dispatcher_waiting_orders_rush_first():
    world = make_world()

    result = load(world, world.dispatcher)

    assert [
        order.reference_code
        for order in result.waiting_orders
    ] == [
        world.other_rush.reference_code,
        world.placed.reference_code,
    ]


def test_dispatcher_active_trips_delayed_first():
    world = make_world()

    result = load(world, world.dispatcher)

    assert result.active_trips == 2
    assert result.delayed_active_trips == 1
    assert [trip.driver_name for trip in result.trips] == [
        "Karim Ali",
        "Rahim Uddin",
    ]
    assert result.trips[0].is_delayed is True


def test_dispatcher_trip_details():
    world = make_world()

    trip = load(world, world.dispatcher).trips[1]

    assert trip.trip_id == str(world.active.id)
    assert trip.vehicle_registration == "DHA-11-2233"
    assert trip.order_count == 1
    assert trip.delivered_count == 0
    # 250 kg on a 1000 kg vehicle.
    assert trip.weight_used_percent == 25.0


def test_lists_are_limited():
    world = make_world()
    world.orders.extend(
        make_order(world.customer) for _ in range(10)
    )

    result = load(world, world.dispatcher)

    assert len(result.waiting_orders) == service.LIST_LIMIT
    assert result.orders_to_prepare == 11


def test_dispatcher_vehicles_and_fuel():
    world = make_world()

    result = load(world, world.dispatcher)

    assert result.total_vehicles == 3
    assert result.dispatchable_vehicles == 2
    assert result.vehicles_needing_service == 1
    assert result.trips_without_fuel_log == 1
    assert result.unusual_fuel_logs == 1


# ---------------------------------------------------
# Driver
# ---------------------------------------------------

def test_driver_sees_only_own_trips():
    world = make_world()

    result = load(world, world.driver_user)

    assert result.role == "driver"
    assert result.profile_linked is True
    assert result.active_trips == 1
    assert [trip.trip_id for trip in result.trips] == [
        str(world.active.id)
    ]


def test_driver_order_counts_are_own():
    world = make_world()

    result = load(world, world.driver_user)

    assert result.orders_to_deliver == 1
    assert result.delivered_today == 1
    assert result.delivered_total == 1


def test_driver_performance_and_fuel_are_own():
    world = make_world()

    result = load(world, world.driver_user)

    # The delayed trip and the fuel log belong to the
    # other driver.
    assert result.performance.on_time_percent == 100.0
    assert result.fuel.log_count == 0
    assert result.trips_without_fuel_log == 1

    other = load(world, world.other_driver_user)

    assert other.performance.on_time_percent == 0.0
    assert other.fuel.total_fuel_cost == 5000.0
    assert other.trips_without_fuel_log == 0


def test_driver_without_profile_gets_no_records():
    world = make_world()

    result = load(world, make_user(Role.DRIVER))

    assert result.profile_linked is False
    assert result.active_trips == 0
    assert result.delivered_total == 0
    assert result.fuel.log_count == 0
    assert result.trips == []


# ---------------------------------------------------
# Customer
# ---------------------------------------------------

def test_customer_sees_only_own_orders():
    world = make_world()

    result = load(world, world.customer)

    assert result.role == "customer"
    assert result.total_orders == 3
    assert result.orders_in_progress == 2
    assert {
        order.reference_code
        for order in result.recent_orders
    } == {
        world.placed.reference_code,
        world.on_road.reference_code,
        world.delivered.reference_code,
    }


def test_customer_charges_use_own_priced_orders():
    world = make_world()

    result = load(world, world.customer)

    assert result.total_charges == 499.75
    assert result.currency == "BDT"
    assert result.unpriced_orders == 1


def test_customer_recent_order_has_eta():
    world = make_world()

    result = load(world, world.customer)

    newest = result.recent_orders[0]

    assert newest.reference_code == (
        world.on_road.reference_code
    )
    assert newest.on_trip is True
    assert newest.eta_status == "en_route"
    assert newest.eta_at == world.active.eta_at


def test_customer_order_without_trip():
    world = make_world()

    result = load(world, world.customer)

    placed = next(
        order
        for order in result.recent_orders
        if order.reference_code == world.placed.reference_code
    )

    assert placed.on_trip is False
    assert placed.eta_status == "not_started"
    assert placed.eta_at is None


def test_customer_delayed_orders():
    world = make_world()

    assert load(world, world.customer).delayed_orders == 0
    assert load(world, world.other_customer).delayed_orders == 1


def test_delivered_order_is_not_shown_as_delayed():
    world = make_world()
    world.done.is_delayed = True

    assert load(world, world.customer).delayed_orders == 0


def test_customer_response_has_no_staff_data():
    world = make_world()

    result = load(world, world.customer).model_dump()

    for name in (
        "users_by_role",
        "vehicles_by_status",
        "fuel",
        "trips",
    ):
        assert name not in result


def test_new_customer_without_orders():
    world = make_world()

    result = load(world, make_user(Role.CUSTOMER))

    assert result.total_orders == 0
    assert result.total_charges == 0
    assert result.recent_orders == []


# ---------------------------------------------------
# API (DashboardRouter)
# ---------------------------------------------------

def make_app(user=None):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    if user is not None:
        app.dependency_overrides[
            get_current_user
        ] = lambda: user

    return app


async def call_api(app, url=URL):
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as http:
        return await http.get(url)


def test_api_requires_login():
    response = asyncio.run(call_api(make_app()))

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("user_name", "role"),
    [
        ("admin", "admin"),
        ("dispatcher", "dispatcher"),
        ("driver_user", "driver"),
        ("customer", "customer"),
    ],
)
def test_api_returns_the_dashboard_of_the_own_role(
    user_name,
    role,
):
    world = make_world()

    with database(world):
        response = asyncio.run(
            call_api(make_app(getattr(world, user_name)))
        )

    assert response.status_code == 200
    assert response.json()["role"] == role


def test_api_ignores_a_requested_role():
    world = make_world()

    with database(world):
        response = asyncio.run(
            call_api(
                make_app(world.customer),
                f"{URL}?role=admin",
            )
        )

    assert response.json()["role"] == "customer"


def test_api_forbidden_role():
    with patch(
        "app.controllers.role_dashboards_controller"
        ".get_role_dashboard",
        AsyncMock(
            side_effect=service.DashboardForbiddenError(
                "No dashboard is available for this role."
            )
        ),
    ):
        response = asyncio.run(
            call_api(make_app(make_user(Role.ADMIN)))
        )

    assert response.status_code == 403