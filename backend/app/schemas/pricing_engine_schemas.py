from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class PriceQuoteRequest(BaseModel):
    """
    Same limits as the F6 order form, so a quote can
    always be turned into a real order.
    """

    model_config = ConfigDict(extra="forbid")

    pickup_address: str = Field(
        min_length=5,
        max_length=500,
    )

    delivery_address: str = Field(
        min_length=5,
        max_length=500,
    )

    weight_kg: float = Field(
        gt=0,
        le=50000,
        allow_inf_nan=False,
    )

    is_rush: bool = False

    @field_validator(
        "pickup_address",
        "delivery_address",
        mode="before",
    )
    @classmethod
    def normalize_address(cls, value):
        if isinstance(value, str):
            return " ".join(value.strip().split())
        return value

    @model_validator(mode="after")
    def validate_addresses(self):
        if (
            self.pickup_address.casefold()
            == self.delivery_address.casefold()
        ):
            raise ValueError(
                "Pickup and delivery addresses "
                "must be different."
            )

        return self


class PricingRulesResponse(BaseModel):
    currency: str
    rate_per_km: float
    rate_per_kg: float
    rush_fee: float
    adverse_weather_surcharge: float
    severe_weather_surcharge: float
    severe_wind_speed_mps: float
    formula: str


class PriceBreakdownResponse(BaseModel):
    currency: str

    distance_km: float
    distance_source: str
    is_distance_estimate: bool
    rate_per_km: float
    distance_charge: float

    weight_kg: float
    rate_per_kg: float
    weight_charge: float

    is_rush: bool
    rush_fee: float

    weather_level: str
    weather_condition: str | None
    weather_description: str | None
    wind_speed_mps: float | None
    weather_source: str
    weather_surcharge: float

    total: float
    calculated_at: datetime


class OrderPriceResponse(BaseModel):
    order_id: str
    reference_code: str
    priced: bool
    price: PriceBreakdownResponse | None