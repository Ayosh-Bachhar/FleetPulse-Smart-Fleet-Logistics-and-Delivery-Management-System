from datetime import datetime
from typing import Literal

from pydantic import BaseModel


EtaStatusValue = Literal[
    "not_started",
    "waiting",
    "en_route",
    "arrived",
]


class EtaTripResponse(BaseModel):
    """
    F15 - ETA of one trip (Dispatcher and Driver).
    """

    trip_id: str
    vehicle_registration: str
    driver_name: str
    order_count: int
    trip_status: str

    eta_status: EtaStatusValue
    eta_started_at: datetime | None
    planned_arrival_at: datetime | None
    eta_at: datetime | None

    eta_remaining_km: float | None
    eta_average_speed_kmh: float | None

    eta_delay_minutes: float | None
    is_delayed: bool
    delay_threshold_minutes: int

    arrived_at: datetime | None
    eta_updated_at: datetime | None


class EtaTripListResponse(BaseModel):
    items: list[EtaTripResponse]
    total: int
    page: int
    page_size: int


class CustomerOrderEtaResponse(BaseModel):
    """
    F15 - ETA of one of the customer's own orders.

    Driver and vehicle details are not shown
    to customers.
    """

    order_id: str
    reference_code: str
    delivery_address: str
    order_status: str
    delivered_at: datetime | None

    trip_status: str | None

    eta_status: EtaStatusValue
    planned_arrival_at: datetime | None
    eta_at: datetime | None
    eta_remaining_km: float | None

    eta_delay_minutes: float | None
    is_delayed: bool
    delay_threshold_minutes: int

    eta_updated_at: datetime | None


class CustomerOrderEtaListResponse(BaseModel):
    items: list[CustomerOrderEtaResponse]
    total: int