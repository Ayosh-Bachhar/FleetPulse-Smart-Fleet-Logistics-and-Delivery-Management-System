from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class FuelLogCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: str = Field(min_length=24, max_length=24)

    # Optional: when empty, the trip's actual distance
    # recorded at F11 completion is used.
    distance_km: float | None = Field(
        default=None,
        gt=0,
        le=5000,
        allow_inf_nan=False,
    )

    fuel_litres: float = Field(
        gt=0,
        le=1000,
        allow_inf_nan=False,
    )

    fuel_price_per_litre: float = Field(
        gt=0,
        le=1000,
        allow_inf_nan=False,
    )

    notes: str | None = Field(
        default=None,
        max_length=500,
    )

    @field_validator("trip_id", mode="before")
    @classmethod
    def clean_trip_id(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("notes", mode="before")
    @classmethod
    def clean_notes(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        return value


class FuelLogResponse(BaseModel):
    id: str
    trip_id: str
    vehicle_id: str
    driver_id: str
    recorded_by: str

    vehicle_registration: str
    vehicle_type: str
    driver_name: str

    distance_km: float
    fuel_litres: float
    fuel_price_per_litre: float
    fuel_cost: float
    currency: str

    efficiency_km_per_l: float
    expected_min_km_per_l: float | None
    expected_max_km_per_l: float | None

    is_unusual: bool
    consumption_note: str
    notes: str | None

    trip_completed_at: datetime | None
    created_at: datetime


class FuelLogListResponse(BaseModel):
    items: list[FuelLogResponse]
    total: int
    page: int
    page_size: int


class FuelLogSummary(BaseModel):
    log_count: int
    total_distance_km: float
    total_fuel_litres: float
    total_fuel_cost: float
    currency: str
    average_efficiency_km_per_l: float
    unusual_count: int


class EligibleTripResponse(BaseModel):
    trip_id: str
    vehicle_id: str
    vehicle_registration: str
    vehicle_type: str
    driver_name: str
    actual_distance_km: float | None
    estimated_distance_km: float | None
    completed_at: datetime | None


class EfficiencyLimitResponse(BaseModel):
    vehicle_type: str
    min_km_per_l: float
    max_km_per_l: float


class FuelLimitsResponse(BaseModel):
    currency: str
    limits: list[EfficiencyLimitResponse]