from datetime import datetime
from typing import Literal

from pydantic import BaseModel


EtaStatusValue = Literal[
    "not_started",
    "waiting",
    "en_route",
    "arrived",
]


class PublicTrackingResponse(BaseModel):
    """
    F17 - What anyone with the tracking link sees.

    Only the order's status and ETA. No customer,
    driver, vehicle, address or GPS coordinates.
    """

    reference_code: str
    order_status: str
    placed_at: datetime
    delivered_at: datetime | None

    # True while the order is on a dispatched trip.
    on_trip: bool

    # F15 ETA of the trip (time the vehicle reaches
    # its last stop). None when there is no ETA yet.
    eta_status: EtaStatusValue
    eta_at: datetime | None
    planned_arrival_at: datetime | None
    eta_remaining_km: float | None
    eta_delay_minutes: float | None
    is_delayed: bool
    eta_updated_at: datetime | None

    # F14 PositionUpdate (no coordinates).
    vehicle_status: str | None
    progress_percent: float | None
    position_updated_at: datetime | None


class MyOrderTrackingResponse(PublicTrackingResponse):
    """
    F17 - One of the customer's own orders (MyOrders).

    Adds the details only the owner should see.
    """

    order_id: str
    pickup_address: str
    delivery_address: str
    public_tracking_uuid: str


class MyOrderTrackingListResponse(BaseModel):
    items: list[MyOrderTrackingResponse]
    total: int