from enum import Enum

from bson import ObjectId
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

from app.models.order import OrderStatus
from app.models.vehicle import VehicleStatus


# Same limit as F11, so a load that F7 checks can
# always be sent to dispatch unchanged.
MAX_ORDERS_PER_LOAD = 20


class CapacityCheckStatus(str, Enum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class CapacityCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vehicle_id: str
    order_ids: list[str] = Field(
        min_length=1,
        max_length=MAX_ORDERS_PER_LOAD,
    )

    @field_validator("vehicle_id")
    @classmethod
    def validate_vehicle_id(cls, value):
        if not ObjectId.is_valid(value):
            raise ValueError("Invalid vehicle ID.")
        return value

    @field_validator("order_ids")
    @classmethod
    def validate_order_ids(cls, values):
        if any(not ObjectId.is_valid(value) for value in values):
            raise ValueError("Invalid order ID.")

        if len(values) != len(set(values)):
            raise ValueError("Duplicate orders are not allowed.")

        return values


class CapacityOrderLine(BaseModel):
    id: str
    reference_code: str
    weight_kg: float
    volume_m3: float
    status: OrderStatus


class CapacityCheckResponse(BaseModel):
    status: CapacityCheckStatus
    accepted: bool
    reasons: list[str]

    vehicle_id: str
    vehicle_registration: str
    vehicle_type: str
    vehicle_status: VehicleStatus

    # Set only when an existing F11 trip was checked.
    trip_id: str | None = None

    order_count: int
    orders: list[CapacityOrderLine]

    total_weight_kg: float
    total_volume_m3: float

    capacity_kg: float
    volume_capacity_m3: float | None

    remaining_weight_kg: float
    remaining_volume_m3: float | None

    weight_used_percent: float
    volume_used_percent: float | None

    weight_within_limit: bool
    volume_within_limit: bool