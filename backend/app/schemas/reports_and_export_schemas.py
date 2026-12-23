from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.fuel_and_mileage_log_schemas import (
    FuelLogSummary,
)
from app.schemas.role_dashboards_schemas import (
    DeliveryPerformance,
)


# on_time:      arrived within the F15 delay limit
# delayed:      arrived later than the F15 delay limit
# not_measured: completed, but the simulated vehicle
#               never reached the last stop
DelayResult = Literal[
    "on_time",
    "delayed",
    "not_measured",
]


class ReportPeriod(BaseModel):
    """Bangladesh days. Both days are included."""

    date_from: date
    date_to: date


# ---------------------------------------------------
# Delivery delays
# ---------------------------------------------------

class DelayReportRow(BaseModel):
    trip_id: str
    completed_at: datetime

    vehicle_registration: str
    driver_name: str
    order_count: int

    # F15 result saved on the trip.
    planned_arrival_at: datetime | None = None
    arrived_at: datetime | None = None

    # Positive = late, negative = early.
    delay_minutes: float | None = None
    result: DelayResult

    # Last F14 position of the trip (simulated distance).
    gps_distance_km: float | None = None


class DelayReportResponse(BaseModel):
    period: ReportPeriod
    delay_limit_minutes: int

    performance: DeliveryPerformance

    # Delayed trips only. None when no trip was delayed.
    average_delay_minutes: float | None = None
    longest_delay_minutes: float | None = None

    rows: list[DelayReportRow]


# ---------------------------------------------------
# Fuel costs
# ---------------------------------------------------

class FuelCostReportRow(BaseModel):
    trip_id: str
    completed_at: datetime

    vehicle_registration: str
    vehicle_type: str
    driver_name: str

    distance_km: float
    fuel_litres: float
    fuel_price_per_litre: float
    fuel_cost: float
    currency: str

    efficiency_km_per_l: float
    is_unusual: bool


class FuelCostReportResponse(BaseModel):
    period: ReportPeriod

    summary: FuelLogSummary

    # Completed trips whose fuel cost is not known yet.
    trips_without_fuel_log: int

    rows: list[FuelCostReportRow]