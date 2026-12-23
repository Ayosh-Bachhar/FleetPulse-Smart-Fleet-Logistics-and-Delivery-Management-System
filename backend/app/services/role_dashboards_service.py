import asyncio
from datetime import datetime, time, timedelta, timezone

from app.models.driver import Driver
from app.models.fuel_log import FuelLog
from app.models.order import Order, OrderStatus
from app.models.pricing_rules import PRICE_CURRENCY
from app.models.trip import Trip, TripStatus
from app.models.user import Role, User
from app.models.vehicle import (
    Vehicle,
    VehicleStatus,
    is_vehicle_dispatchable,
    is_vehicle_maintenance_due,
)

from app.schemas.role_dashboards_schemas import (
    AdminDashboardResponse,
    CountItem,
    CustomerDashboardResponse,
    DailyDeliveries,
    DashboardCustomerOrder,
    DashboardTrip,
    DashboardWaitingOrder,
    DeliveryPerformance,
    DispatcherDashboardResponse,
    DriverDashboardResponse,
)

from app.services.capacity_check_service import (
    to_decimal,
    used_percent,
)
from app.services.fuel_and_mileage_log_service import (
    get_fuel_summary,
    summarize_fuel_logs,
)
from app.services.order_lifecycle_service import (
    assigned_trip_ids,
    driver_for_user,
)


# "Today" on the dashboards is the Bangladesh day.
BD_TIMEZONE = timezone(timedelta(hours=6))

DELIVERY_CHART_DAYS = 7

# Rows in the short lists on the dashboards.
LIST_LIMIT = 5


class DashboardForbiddenError(Exception):
    pass


# ---------------------------------------------------
# Building blocks (no database)
# ---------------------------------------------------

def now_utc():
    return datetime.now(timezone.utc)


def as_utc(value):
    # MongoDB returns UTC times without a timezone.
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value


def start_of_day(now, days_ago=0):
    """Bangladesh midnight, as a UTC datetime."""

    day = (
        now.astimezone(BD_TIMEZONE).date()
        - timedelta(days=days_ago)
    )

    return datetime.combine(
        day,
        time.min,
        tzinfo=BD_TIMEZONE,
    ).astimezone(timezone.utc)


def count_values(values, enum_class):
    """Count every enum value, including the zeros."""

    values = list(values)

    return [
        CountItem(
            key=member.value,
            count=values.count(member),
        )
        for member in enum_class
    ]


def count_of(items, member):
    return next(
        item.count
        for item in items
        if item.key == member.value
    )


def total_of(items):
    return sum(item.count for item in items)


def deliveries_per_day(orders, now):
    """Delivered orders per Bangladesh day, oldest first."""

    today = now.astimezone(BD_TIMEZONE).date()

    days = [
        today - timedelta(days=days_ago)
        for days_ago in range(DELIVERY_CHART_DAYS - 1, -1, -1)
    ]

    delivered_days = [
        as_utc(order.delivered_at)
        .astimezone(BD_TIMEZONE)
        .date()
        for order in orders
    ]

    return [
        DailyDeliveries(
            day=day,
            delivered=delivered_days.count(day),
        )
        for day in days
    ]


def build_performance(completed, measured, delayed):
    on_time = measured - delayed

    return DeliveryPerformance(
        completed_trips=completed,
        measured_trips=measured,
        on_time_trips=on_time,
        delayed_trips=delayed,
        on_time_percent=(
            round(on_time / measured * 100, 1)
            if measured > 0
            else None
        ),
    )


def needs_service(vehicle):
    # Same rule as the F4 "needs attention" filter.
    return (
        is_vehicle_maintenance_due(vehicle)
        or vehicle.status == VehicleStatus.MAINTENANCE
    )


def trip_to_dashboard(trip, vehicle, driver, delivered):
    return DashboardTrip(
        trip_id=str(trip.id),
        vehicle_registration=(
            vehicle.registration_number
            if vehicle is not None
            else "Unknown vehicle"
        ),
        driver_name=(
            driver.full_name
            if driver is not None
            else "Unknown driver"
        ),
        start_at=as_utc(trip.start_at),
        end_at=as_utc(trip.end_at),
        order_count=len(trip.order_ids),
        delivered_count=delivered,
        weight_used_percent=(
            used_percent(
                to_decimal(trip.total_weight_kg),
                to_decimal(vehicle.capacity_kg),
            )
            if vehicle is not None
            else None
        ),
        eta_status=trip.eta_status,
        eta_at=as_utc(trip.eta_at),
        eta_delay_minutes=trip.eta_delay_minutes,
        is_delayed=trip.is_delayed,
    )


def customer_order_to_dashboard(order, trip=None):
    return DashboardCustomerOrder(
        order_id=str(order.id),
        reference_code=order.reference_code,
        delivery_address=order.delivery_address,
        order_status=order.status,
        created_at=as_utc(order.created_at),
        delivered_at=as_utc(order.delivered_at),
        on_trip=trip is not None,
        eta_status=(
            trip.eta_status
            if trip is not None
            else "not_started"
        ),
        eta_at=(
            as_utc(trip.eta_at)
            if trip is not None
            else None
        ),
        is_delayed=is_order_delayed(order, trip),
    )


def is_order_delayed(order, trip):
    return (
        trip is not None
        and order.status != OrderStatus.DELIVERED
        and trip.is_delayed
    )


# ---------------------------------------------------
# Database helpers
# ---------------------------------------------------

async def count(model, filters):
    return await model.find(filters).count()


async def count_by(model, field, enum_class, filters=None):
    """Count the documents for every value of an enum."""

    counts = await asyncio.gather(*[
        count(
            model,
            {**(filters or {}), field: member.value},
        )
        for member in enum_class
    ])

    return [
        CountItem(key=member.value, count=value)
        for member, value in zip(enum_class, counts)
    ]


async def count_delivered_today(now, filters=None):
    return await count(Order, {
        **(filters or {}),
        "status": OrderStatus.DELIVERED.value,
        "delivered_at": {"$gte": start_of_day(now)},
    })


async def load_performance(filters=None):
    completed_filter = {
        **(filters or {}),
        "status": TripStatus.COMPLETED.value,
    }

    # F15 keeps the final delay once the vehicle arrived.
    measured_filter = {
        **completed_filter,
        "eta_status": "arrived",
    }

    completed, measured, delayed = await asyncio.gather(
        count(Trip, completed_filter),
        count(Trip, measured_filter),
        count(Trip, {**measured_filter, "is_delayed": True}),
    )

    return build_performance(completed, measured, delayed)


async def count_active_trips(filters=None):
    """Returns (active trips, delayed active trips)."""

    active_filter = {
        **(filters or {}),
        "status": TripStatus.DISPATCHED.value,
    }

    return await asyncio.gather(
        count(Trip, active_filter),
        count(Trip, {**active_filter, "is_delayed": True}),
    )


async def count_trips_without_fuel_log(filters=None):
    """
    F5 allows one fuel log per completed trip, so the
    difference is the number of logs still missing.
    """
    completed, logged = await asyncio.gather(
        count(Trip, {
            **(filters or {}),
            "status": TripStatus.COMPLETED.value,
        }),
        count(FuelLog, filters or {}),
    )

    return max(0, completed - logged)


async def load_dashboard_trip(trip):
    vehicle, driver, delivered = await asyncio.gather(
        Vehicle.get(trip.vehicle_id),
        Driver.get(trip.driver_id),
        count(Order, {
            "_id": {"$in": trip.order_ids},
            "status": OrderStatus.DELIVERED.value,
        }),
    )

    return trip_to_dashboard(
        trip,
        vehicle,
        driver,
        delivered,
    )


async def list_active_trips(filters=None):
    """Active trips, delayed trips first."""

    trips = await (
        Trip.find({
            **(filters or {}),
            "status": TripStatus.DISPATCHED.value,
        })
        .sort("-is_delayed", "start_at")
        .limit(LIST_LIMIT)
        .to_list()
    )

    return await asyncio.gather(*[
        load_dashboard_trip(trip) for trip in trips
    ])


async def list_waiting_orders(filters):
    """Orders not on a trip yet, rush and oldest first."""

    orders = await (
        Order.find(filters)
        .sort("-is_rush", "created_at")
        .limit(LIST_LIMIT)
        .to_list()
    )

    return [
        DashboardWaitingOrder(
            order_id=str(order.id),
            reference_code=order.reference_code,
            delivery_address=order.delivery_address,
            weight_kg=order.weight_kg,
            is_rush=order.is_rush,
            order_status=order.status,
            created_at=as_utc(order.created_at),
        )
        for order in orders
    ]


# ---------------------------------------------------
# Admin: company-wide statistics
# ---------------------------------------------------

async def build_admin_dashboard(current_user):
    now = now_utc()

    (
        users_by_role,
        orders_by_status,
        recent_deliveries,
        vehicles,
        (active_trips, delayed_trips),
        performance,
        fuel,
    ) = await asyncio.gather(
        count_by(User, "role", Role, {"is_active": True}),
        count_by(Order, "status", OrderStatus),
        Order.find({
            "status": OrderStatus.DELIVERED.value,
            "delivered_at": {
                "$gte": start_of_day(
                    now,
                    DELIVERY_CHART_DAYS - 1,
                ),
            },
        }).to_list(),
        Vehicle.find({}).to_list(),
        count_active_trips(),
        load_performance(),
        get_fuel_summary(current_user),
    )

    per_day = deliveries_per_day(recent_deliveries, now)

    return AdminDashboardResponse(
        generated_at=now,
        active_users=total_of(users_by_role),
        users_by_role=users_by_role,
        total_orders=total_of(orders_by_status),
        orders_by_status=orders_by_status,
        delivered_today=per_day[-1].delivered,
        deliveries_last_7_days=per_day,
        total_vehicles=len(vehicles),
        vehicles_by_status=count_values(
            [vehicle.status for vehicle in vehicles],
            VehicleStatus,
        ),
        vehicles_needing_service=sum(
            needs_service(vehicle) for vehicle in vehicles
        ),
        active_trips=active_trips,
        delayed_active_trips=delayed_trips,
        performance=performance,
        fuel=fuel,
    )


# ---------------------------------------------------
# Dispatcher: today's work
# ---------------------------------------------------

async def build_dispatcher_dashboard(current_user):
    now = now_utc()

    waiting_filter = {
        "status": {
            "$in": [
                OrderStatus.PLACED.value,
                OrderStatus.WAREHOUSE.value,
            ],
        },
        "trip_id": None,
    }

    (
        orders_by_status,
        ready_to_dispatch,
        rush_waiting,
        delivered_today,
        (active_trips, delayed_trips),
        vehicles,
        missing_fuel_logs,
        unusual_fuel_logs,
        trips,
        waiting_orders,
    ) = await asyncio.gather(
        count_by(Order, "status", OrderStatus),
        # F11 can dispatch Warehouse orders without a trip.
        count(Order, {
            "status": OrderStatus.WAREHOUSE.value,
            "trip_id": None,
        }),
        count(Order, {**waiting_filter, "is_rush": True}),
        count_delivered_today(now),
        count_active_trips(),
        Vehicle.find({}).to_list(),
        count_trips_without_fuel_log(),
        count(FuelLog, {"is_unusual": True}),
        list_active_trips(),
        list_waiting_orders(waiting_filter),
    )

    return DispatcherDashboardResponse(
        generated_at=now,
        total_orders=total_of(orders_by_status),
        orders_by_status=orders_by_status,
        orders_to_prepare=count_of(
            orders_by_status,
            OrderStatus.PLACED,
        ),
        orders_ready_to_dispatch=ready_to_dispatch,
        rush_orders_waiting=rush_waiting,
        delivered_today=delivered_today,
        active_trips=active_trips,
        delayed_active_trips=delayed_trips,
        total_vehicles=len(vehicles),
        dispatchable_vehicles=sum(
            is_vehicle_dispatchable(vehicle)
            for vehicle in vehicles
        ),
        vehicles_needing_service=sum(
            needs_service(vehicle) for vehicle in vehicles
        ),
        trips_without_fuel_log=missing_fuel_logs,
        unusual_fuel_logs=unusual_fuel_logs,
        trips=trips,
        waiting_orders=waiting_orders,
    )


# ---------------------------------------------------
# Driver: only the driver's own trips
# ---------------------------------------------------

async def build_driver_dashboard(current_user):
    now = now_utc()

    driver = await driver_for_user(current_user)

    if driver is None:
        # Never fall back to other drivers' records.
        return DriverDashboardResponse(
            generated_at=now,
            profile_linked=False,
            active_trips=0,
            orders_to_deliver=0,
            delivered_today=0,
            delivered_total=0,
            performance=build_performance(0, 0, 0),
            trips_without_fuel_log=0,
            fuel=summarize_fuel_logs([]),
            trips=[],
        )

    own = {"driver_id": driver.id}

    # Same rule as F9: orders on this driver's trips.
    own_orders = {
        "trip_id": {"$in": await assigned_trip_ids(driver)},
    }

    (
        (active_trips, _),
        orders_to_deliver,
        delivered_today,
        delivered_total,
        performance,
        missing_fuel_logs,
        fuel,
        trips,
    ) = await asyncio.gather(
        count_active_trips(own),
        count(Order, {
            **own_orders,
            "status": {"$ne": OrderStatus.DELIVERED.value},
        }),
        count_delivered_today(now, own_orders),
        count(Order, {
            **own_orders,
            "status": OrderStatus.DELIVERED.value,
        }),
        load_performance(own),
        count_trips_without_fuel_log(own),
        get_fuel_summary(current_user),
        list_active_trips(own),
    )

    return DriverDashboardResponse(
        generated_at=now,
        profile_linked=True,
        active_trips=active_trips,
        orders_to_deliver=orders_to_deliver,
        delivered_today=delivered_today,
        delivered_total=delivered_total,
        performance=performance,
        trips_without_fuel_log=missing_fuel_logs,
        fuel=fuel,
        trips=trips,
    )


# ---------------------------------------------------
# Customer: only the customer's own orders
# ---------------------------------------------------

async def build_customer_dashboard(current_user):
    orders = await (
        Order.find({"customer_id": current_user.id})
        .sort("-created_at")
        .to_list()
    )

    trip_ids = list({
        order.trip_id
        for order in orders
        if order.trip_id is not None
    })

    trips = (
        await Trip.find({"_id": {"$in": trip_ids}}).to_list()
        if trip_ids
        else []
    )

    trips_by_id = {trip.id: trip for trip in trips}

    by_status = count_values(
        [order.status for order in orders],
        OrderStatus,
    )

    priced = [
        order.price
        for order in orders
        if order.price is not None
    ]

    return CustomerDashboardResponse(
        generated_at=now_utc(),
        total_orders=len(orders),
        orders_by_status=by_status,
        orders_in_progress=(
            len(orders)
            - count_of(by_status, OrderStatus.DELIVERED)
        ),
        delayed_orders=sum(
            is_order_delayed(
                order,
                trips_by_id.get(order.trip_id),
            )
            for order in orders
        ),
        total_charges=round(
            sum(price.total for price in priced),
            2,
        ),
        currency=PRICE_CURRENCY,
        unpriced_orders=len(orders) - len(priced),
        recent_orders=[
            customer_order_to_dashboard(
                order,
                trips_by_id.get(order.trip_id),
            )
            for order in orders[:LIST_LIMIT]
        ],
    )


# ---------------------------------------------------
# Entry point
# ---------------------------------------------------

DASHBOARD_BUILDERS = {
    Role.ADMIN: build_admin_dashboard,
    Role.DISPATCHER: build_dispatcher_dashboard,
    Role.DRIVER: build_driver_dashboard,
    Role.CUSTOMER: build_customer_dashboard,
}


async def get_role_dashboard(current_user):
    """
    The role comes from the logged-in account, never
    from the request, so nobody can ask for another
    role's dashboard.
    """
    builder = DASHBOARD_BUILDERS.get(current_user.role)

    if builder is None:
        raise DashboardForbiddenError(
            "No dashboard is available for this role."
        )

    return await builder(current_user)