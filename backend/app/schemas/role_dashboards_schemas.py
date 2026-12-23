from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.models.order import OrderStatus
from app.models.trip import EtaStatus
from app.schemas.fuel_and_mileage_log_schemas import (
    FuelLogSummary,
)


# ---------------------------------------------------
# Shared parts
# ---------------------------------------------------

class CountItem(BaseModel):
    """One line of a breakdown, e.g. key "placed", 4."""

    key: str
    count: int


class DailyDeliveries(BaseModel):
    day: date
    delivered: int


class DeliveryPerformance(BaseModel):
    """
    On-time result of completed trips.

    Only trips whose vehicle reached the last stop
    (F15) have a final delay, so only they are measured.
    """

    completed_trips: int
    measured_trips: int
    on_time_trips: int
    delayed_trips: int

    # None when no completed trip was measured yet.
    on_time_percent: float | None = None


class DashboardTrip(BaseModel):
    trip_id: str
    vehicle_registration: str
    driver_name: str

    start_at: datetime
    end_at: datetime

    order_count: int
    delivered_count: int
    weight_used_percent: float | None = None

    eta_status: EtaStatus
    eta_at: datetime | None = None
    eta_delay_minutes: float | None = None
    is_delayed: bool


class DashboardWaitingOrder(BaseModel):
    order_id: str
    reference_code: str
    delivery_address: str
    weight_kg: float
    is_rush: bool
    order_status: OrderStatus
    created_at: datetime


class DashboardCustomerOrder(BaseModel):
    order_id: str
    reference_code: str
    delivery_address: str
    order_status: OrderStatus
    created_at: datetime
    delivered_at: datetime | None = None

    # F15 ETA of the order's trip.
    on_trip: bool
    eta_status: EtaStatus
    eta_at: datetime | None = None
    is_delayed: bool


# ---------------------------------------------------
# One response per role
# ---------------------------------------------------

class AdminDashboardResponse(BaseModel):
    role: Literal["admin"] = "admin"
    generated_at: datetime

    active_users: int
    users_by_role: list[CountItem]

    total_orders: int
    orders_by_status: list[CountItem]
    delivered_today: int
    deliveries_last_7_days: list[DailyDeliveries]

    total_vehicles: int
    vehicles_by_status: list[CountItem]
    vehicles_needing_service: int

    active_trips: int
    delayed_active_trips: int
    performance: DeliveryPerformance

    fuel: FuelLogSummary


class DispatcherDashboardResponse(BaseModel):
    role: Literal["dispatcher"] = "dispatcher"
    generated_at: datetime

    total_orders: int
    orders_by_status: list[CountItem]
    orders_to_prepare: int
    orders_ready_to_dispatch: int
    rush_orders_waiting: int
    delivered_today: int

    active_trips: int
    delayed_active_trips: int

    total_vehicles: int
    dispatchable_vehicles: int
    vehicles_needing_service: int

    trips_without_fuel_log: int
    unusual_fuel_logs: int

    trips: list[DashboardTrip]
    waiting_orders: list[DashboardWaitingOrder]


class DriverDashboardResponse(BaseModel):
    role: Literal["driver"] = "driver"
    generated_at: datetime

    # False until F2 links this login to a driver profile.
    profile_linked: bool

    active_trips: int
    orders_to_deliver: int
    delivered_today: int
    delivered_total: int

    performance: DeliveryPerformance

    trips_without_fuel_log: int
    fuel: FuelLogSummary

    trips: list[DashboardTrip]


class CustomerDashboardResponse(BaseModel):
    role: Literal["customer"] = "customer"
    generated_at: datetime

    total_orders: int
    orders_by_status: list[CountItem]
    orders_in_progress: int
    delayed_orders: int

    # F8 prices of the customer's own orders.
    total_charges: float
    currency: str
    unpriced_orders: int

    recent_orders: list[DashboardCustomerOrder]


# FastAPI picks the right model from "role".
RoleDashboardResponse = Annotated[
    AdminDashboardResponse
    | DispatcherDashboardResponse
    | DriverDashboardResponse
    | CustomerDashboardResponse,
    Field(discriminator="role"),
]