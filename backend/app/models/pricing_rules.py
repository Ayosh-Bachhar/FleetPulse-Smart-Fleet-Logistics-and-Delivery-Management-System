from datetime import datetime, timezone

from beanie import Document
from pydantic import BaseModel, Field
from pymongo import ASCENDING, IndexModel


# Same currency as F5 fuel costs, so F19/F20 can
# compare delivery charges and fuel costs directly.
PRICE_CURRENCY = "BDT"

ACTIVE_RULES_NAME = "standard"

# Used to create the first rule set automatically.
# Change the stored values in MongoDB later if the
# company changes its prices; old orders keep the
# rates that were used for them (see OrderPrice).
DEFAULT_PRICING_RULES = {
    "rate_per_km": 25.0,
    "rate_per_kg": 5.0,
    "rush_fee": 150.0,
    "adverse_weather_surcharge": 50.0,
    "severe_weather_surcharge": 120.0,
    "severe_wind_speed_mps": 10.8,
}


class PricingRules(Document):
    name: str = ACTIVE_RULES_NAME
    currency: str = PRICE_CURRENCY

    # distance x rate
    rate_per_km: float = Field(ge=0, allow_inf_nan=False)

    # weight charge
    rate_per_kg: float = Field(ge=0, allow_inf_nan=False)

    # rush fee (only when the order is marked rush)
    rush_fee: float = Field(ge=0, allow_inf_nan=False)

    # weather surcharge
    # adverse = rain, drizzle or snow
    # severe  = thunderstorm, squall, tornado,
    #           or wind at/above severe_wind_speed_mps
    adverse_weather_surcharge: float = Field(
        ge=0, allow_inf_nan=False
    )
    severe_weather_surcharge: float = Field(
        ge=0, allow_inf_nan=False
    )
    severe_wind_speed_mps: float = Field(
        gt=0, allow_inf_nan=False
    )

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime | None = None

    class Settings:
        name = "pricing_rules"

        indexes = [
            IndexModel(
                [("name", ASCENDING)],
                unique=True,
                name="unique_pricing_rules_name",
            ),
        ]


class OrderPrice(BaseModel):
    """
    Stored inside each Order (order.price).

    It is a full snapshot: the rates, the distance and
    the weather used at the time, so the total never
    changes later. F19 dashboards and F20 reports read
    order.price.total and the other stored values.
    """

    currency: str = PRICE_CURRENCY

    distance_km: float = Field(ge=0)
    distance_source: str
    is_distance_estimate: bool = False
    rate_per_km: float = Field(ge=0)
    distance_charge: float = Field(ge=0)

    weight_kg: float = Field(gt=0)
    rate_per_kg: float = Field(ge=0)
    weight_charge: float = Field(ge=0)

    is_rush: bool = False
    rush_fee: float = Field(ge=0)

    # none, adverse, severe or unavailable
    weather_level: str
    weather_condition: str | None = None
    weather_description: str | None = None
    wind_speed_mps: float | None = None
    weather_source: str
    weather_surcharge: float = Field(ge=0)

    total: float = Field(ge=0)

    rules_name: str = ACTIVE_RULES_NAME
    calculated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )