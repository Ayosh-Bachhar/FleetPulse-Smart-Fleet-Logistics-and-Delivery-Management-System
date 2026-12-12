from datetime import datetime, timezone

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel


# F5 agreed defaults. F20 Reports must import these
# instead of repeating the numbers.
FUEL_COST_CURRENCY = "BDT"

# Normal fuel efficiency range (km per litre) by vehicle type.
# A log outside its vehicle type's range is flagged as unusual.
FUEL_EFFICIENCY_LIMITS_KM_PER_L = {
    "mini van": (8.0, 14.0),
    "van": (6.0, 11.0),
    "truck": (3.0, 7.0),
}


def get_efficiency_limits(vehicle_type):
    if not isinstance(vehicle_type, str):
        return None

    key = " ".join(vehicle_type.split()).casefold()

    return FUEL_EFFICIENCY_LIMITS_KM_PER_L.get(key)


def calculate_efficiency(distance_km, fuel_litres):
    """Kilometres per litre. Returns 0 instead of dividing by zero."""

    if not fuel_litres or fuel_litres <= 0:
        return 0.0

    return round(distance_km / fuel_litres, 2)


def calculate_fuel_cost(fuel_litres, price_per_litre):
    return round(fuel_litres * price_per_litre, 2)


def evaluate_consumption(vehicle_type, efficiency_km_per_l):
    """Returns (is_unusual, reason, min_limit, max_limit)."""

    limits = get_efficiency_limits(vehicle_type)

    if limits is None:
        return (
            False,
            "No agreed limits for this vehicle type.",
            None,
            None,
        )

    minimum, maximum = limits

    if efficiency_km_per_l < minimum:
        return (
            True,
            "Fuel use is higher than normal for this "
            "vehicle type.",
            minimum,
            maximum,
        )

    if efficiency_km_per_l > maximum:
        return (
            True,
            "Fuel use is lower than normal for this "
            "vehicle type. Check the readings.",
            minimum,
            maximum,
        )

    return False, "Within the normal range.", minimum, maximum


class FuelLog(Document):
    trip_id: PydanticObjectId
    vehicle_id: PydanticObjectId
    driver_id: PydanticObjectId
    recorded_by: PydanticObjectId

    # Snapshots so F20 reports and CSV stay correct
    # even if the vehicle or driver is edited later.
    vehicle_registration: str
    vehicle_type: str
    driver_name: str

    distance_km: float = Field(
        gt=0,
        allow_inf_nan=False,
    )

    fuel_litres: float = Field(
        gt=0,
        allow_inf_nan=False,
    )

    fuel_price_per_litre: float = Field(
        gt=0,
        allow_inf_nan=False,
    )

    fuel_cost: float = Field(
        ge=0,
        allow_inf_nan=False,
    )

    currency: str = FUEL_COST_CURRENCY

    efficiency_km_per_l: float = Field(ge=0)

    expected_min_km_per_l: float | None = None
    expected_max_km_per_l: float | None = None

    is_unusual: bool = False
    consumption_note: str = ""

    notes: str | None = Field(
        default=None,
        max_length=500,
    )

    # Trip completion time, used by F20 date filters.
    trip_completed_at: datetime | None = None

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    class Settings:
        name = "fuel_logs"

        indexes = [
            IndexModel(
                [("trip_id", ASCENDING)],
                unique=True,
                name="unique_fuel_log_trip",
            ),
            IndexModel(
                [
                    ("vehicle_id", ASCENDING),
                    ("trip_completed_at", DESCENDING),
                ],
                name="vehicle_fuel_history",
            ),
            IndexModel(
                [("driver_id", ASCENDING)],
                name="driver_fuel_logs",
            ),
            IndexModel(
                [("is_unusual", ASCENDING)],
                name="unusual_fuel_logs",
            ),
        ]